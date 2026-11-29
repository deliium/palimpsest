"""Explicit async CognitiveLoop with fixed stage order and boundary records.

No LangGraph, LangChain, DAG engine, plugin discovery, or hidden callbacks.
Components are constructor-injected and invoked sequentially.
"""

from __future__ import annotations

import hashlib
import logging
import re
from asyncio import CancelledError
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from inspect import Parameter, signature
from typing import TYPE_CHECKING, Any, Final, Never, Protocol, TypeVar, cast

from agents.cognition.fork_state import (
    CognitiveLoopForkState,
    CognitiveLoopForkStateError,
)

if TYPE_CHECKING:
    from agents.cognition.acceptance_memory import AcceptanceMemoryLedger
    from agents.cognition.competence import CompetenceBeliefPolicy, CompetenceSelfModel
    from agents.cognition.consolidation import OfflineConsolidationPlan
    from agents.cognition.counterfactual import CounterfactualScenario
    from agents.cognition.cultural_narratives import NarrativeCueSummary
    from agents.cognition.experimentation import (
        ExperimentHypothesis,
        ExperimentLedger,
    )
    from agents.cognition.fidelity import CognitiveFidelityDirective
    from agents.cognition.identity import IdentityDissonanceNotice
    from agents.cognition.production import RecipeBeliefSet
    from agents.cognition.reflection import ReflectionPlan, ReflectionPolicy
    from agents.cognition.scarcity_beliefs import ScarcityBeliefLedger
    from agents.cognition.semantic_naming import NamingCueSummary
    from agents.cognition.subjective_value import SubjectiveValuationLedger
    from agents.cognition.symbolic_language import SymbolicCueSummary
    from agents.cognition.territorial import TerritorialClaimPolicy
    from agents.cognition.theory_of_mind import TheoryOfMind
    from agents.cognition.world_model import CausalWorldModel
    from agents.models import AgentId
    from memory.beliefs import BeliefRevisionRequest
    from memory.models import MemoryTrace
    from world.identifiers import EntityId
    from world.observations import Observation
    from world.values import ItemKind

from agents.cognition.contracts import (
    EmotionalStateAppraiser,
    FutureImagination,
    GoalManager,
    IntentionSelector,
    MemoryRetriever,
    MemoryUpdateHook,
    MotivationEvaluator,
    PerceptionInterpreter,
    Planner,
    SelfStateProjector,
    SituationModeler,
)
from agents.cognition.models import (
    ActionDirection,
    ActionPlan,
    CognitionFailureReason,
    CognitiveLoopInput,
    CognitiveLoopProposal,
    CognitiveLoopResult,
    ComponentBoundaryRecord,
    ComponentKind,
    ComponentStatus,
    DecisionMetadata,
    EmotionalStateEvaluation,
    GoalBoard,
    IntentionCode,
    InternalAgentState,
    InterpretedPerception,
    MemoryUpdateIntent,
    MemoryUpdateKind,
    MotivationEvaluation,
    PossibleFutures,
    RetrievedMemoryContext,
    SelectedIntention,
    SelfModel,
    SituationModel,
)
from agents.cognition.routine_policies import (
    RoutineCandidate,
    RoutineDecisionReason,
    RoutineIntent,
    attempt_for_command,
    resolve_routine_candidate,
    screen_observation,
)
from llm.routing import CognitiveModelTask
from world.actions import (
    AgentCommand,
    Experiment,
    Give,
    Talk,
    Tell,
    Wait,
    require_agent_command,
)

__all__ = [
    "COMPONENT_VERSION",
    "CognitiveLoop",
    "CognitiveLoopError",
    "CognitiveLoopFailure",
]

_NARRATIVE_TOKEN_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

_LOG: Final[logging.Logger] = logging.getLogger("agents.cognition.loop")
COMPONENT_VERSION: Final[str] = "v1"


def _critical_prospective_eligible(
    observation: object,
    *,
    routed_tasks: frozenset[object],
    routed_provider: object | None,
) -> bool:
    """Whether one ordinary prospective call may use the critical route."""
    if (
        routed_provider is None
        or CognitiveModelTask.CRITICAL_DECISION not in routed_tasks
    ):
        return False
    body = getattr(observation, "self_body", None)
    health = getattr(body, "health", None)
    if health is None or getattr(health, "value", 100.0) > 25.0:
        return False
    from world.observations import ObservationAudienceRole

    return any(
        getattr(occurrence, "kind", None) == "attack"
        and getattr(occurrence, "audience_role", None)
        is ObservationAudienceRole.TARGET
        for occurrence in getattr(observation, "occurrences", ())
    )


_STAGE_ORDER: Final[tuple[ComponentKind, ...]] = (
    ComponentKind.PERCEPTION,
    ComponentKind.MEMORY_RETRIEVAL,
    ComponentKind.SITUATION,
    ComponentKind.SELF_STATE,
    ComponentKind.GOAL_MANAGEMENT,
    ComponentKind.EMOTIONAL_STATE,
    ComponentKind.FUTURES,
    ComponentKind.MOTIVATION,
    ComponentKind.INTENTION,
    ComponentKind.PLANNING,
    ComponentKind.MEMORY_UPDATE,
)

T = TypeVar("T")


class _StageRunner(Protocol):
    async def __call__[ResultT](
        self,
        *,
        kind: ComponentKind,
        ordinal: int,
        input_artifact: object,
        awaitable: Awaitable[ResultT],
        expected_type: type[ResultT],
    ) -> ResultT: ...


class CognitiveLoopError(Exception):
    """Terminal loop failure with a safe receipt of completed boundaries."""

    def __init__(self, failure: CognitiveLoopFailure) -> None:
        if type(failure) is not CognitiveLoopFailure:
            raise TypeError("failure must be CognitiveLoopFailure")
        self.failure = failure
        super().__init__(
            f"code={failure.reason.value},component={failure.component_kind.value},"
            f"ordinal={failure.ordinal}"
        )

    def log_fields(self) -> dict[str, object]:
        return self.failure.log_fields()

    def __repr__(self) -> str:
        return f"CognitiveLoopError({self})"


@dataclass(frozen=True, slots=True)
class CognitiveLoopFailure:
    """Typed failure receipt without private model reasoning payloads."""

    invocation_id: str
    agent_id: str
    reason: CognitionFailureReason
    component_kind: ComponentKind
    ordinal: int
    boundary_records: tuple[ComponentBoundaryRecord, ...]

    def __post_init__(self) -> None:
        if type(self.reason) is not CognitionFailureReason:
            raise TypeError("reason must be CognitionFailureReason")
        if type(self.component_kind) is not ComponentKind:
            raise TypeError("component_kind must be ComponentKind")
        if type(self.boundary_records) is not tuple:
            raise TypeError("boundary_records must be a tuple")
        for record in self.boundary_records:
            if type(record) is not ComponentBoundaryRecord:
                raise TypeError(
                    "boundary_records entries must be ComponentBoundaryRecord"
                )

    def log_fields(self) -> dict[str, object]:
        return {
            "invocation_id": self.invocation_id,
            "agent_id": self.agent_id,
            "reason": self.reason.value,
            "component_kind": self.component_kind.value,
            "ordinal": self.ordinal,
            "boundary_count": len(self.boundary_records),
        }

    def __repr__(self) -> str:
        return (
            f"CognitiveLoopFailure(invocation_id={self.invocation_id!r}, "
            f"reason={self.reason.value!r}, "
            f"component_kind={self.component_kind.value!r}, "
            f"ordinal={self.ordinal}, "
            f"boundary_count={len(self.boundary_records)})"
        )


def _tick_memories(
    proposal: CognitiveLoopProposal, updates: tuple[object, ...]
) -> tuple[MemoryTrace, ...]:
    from memory.models import MemoryTrace

    snapshot = proposal.loop_input.snapshot
    memories: list[MemoryTrace] = [] if snapshot is None else list(snapshot.memories)
    seen = {memory.memory_id.value for memory in memories}
    for intent in updates:
        if type(intent) is not MemoryUpdateIntent:
            continue
        if intent.kind is not MemoryUpdateKind.WRITE_MEMORY:
            continue
        memory = intent.memory
        if type(memory) is not MemoryTrace or memory.memory_id.value in seen:
            continue
        memories.append(memory)
        seen.add(memory.memory_id.value)
    return tuple(memories)


def _item_kinds_named(text: str) -> frozenset[ItemKind]:
    from world.values import ItemKind

    tokens = {part.lower() for part in text.replace("-", " ").replace("_", " ").split()}
    return frozenset(kind for kind in ItemKind if kind.value in tokens)


def _resource_loss_kinds(world_model: object | None) -> frozenset[ItemKind]:
    from world.values import ItemKind

    if world_model is None:
        return frozenset()
    by_value = {kind.value: kind for kind in ItemKind}
    found: set[ItemKind] = set()
    for hypothesis in getattr(world_model, "hypotheses", ()):
        values = [atom.value for atom in getattr(hypothesis, "atoms", ())]
        if "resource_loss" not in values:
            continue
        for value in values:
            kind = by_value.get(value)
            if kind is not None:
                found.add(kind)
    return frozenset(found)


def _answered_proposal(observation: object) -> tuple[ItemKind | None, EntityId | None]:
    from world.observations import ObservationAudienceRole
    from world.values import ItemKind

    by_value = {kind.value: kind for kind in ItemKind}
    judgment = None
    counterparty = None
    for occurrence in getattr(observation, "occurrences", ()):
        facts = getattr(occurrence, "public_facts", {})
        if facts.get("kind") != "exchange_proposed":
            continue
        if occurrence.audience_role is not ObservationAudienceRole.TARGET:
            continue
        kinds = facts.get("give_item_kinds", ())
        named = tuple(by_value[token] for token in kinds if token in by_value)
        if not named or occurrence.actor_id is None:
            continue
        judgment = named[0]
        counterparty = occurrence.actor_id
    return judgment, counterparty


def _project_speaker_trust(
    snapshot: object,
    identity: object,
) -> dict[str, float]:
    """Project owner-local directed trust to a conservative [0, 1] value."""
    from social.relationships import RelationshipDimension

    relationships = getattr(snapshot, "relationships", ()) or ()
    trust_by_target: dict[str, float] = {}
    for profile in relationships:
        for dimension in getattr(profile, "dimensions", ()):
            if dimension.dimension is RelationshipDimension.TRUST:
                trust_by_target[profile.target_id.value] = max(
                    0.0, min(1.0, (float(dimension.value) + 1.0) / 2.0)
                )
    projected: dict[str, float] = {}
    counterparts = getattr(identity, "counterparts", ())
    for binding in counterparts:
        projected[binding.agent_id.value] = trust_by_target.get(
            binding.agent_id.value, 0.5
        )
    return projected


class CognitiveLoop:
    """Sequential cognitive pipeline returning one closed ``AgentCommand``."""

    _experiment_ledger: ExperimentLedger | None
    _replication_ledger: object | None
    _measurement_ledger: object | None
    _measurement_enabled: bool
    _medical_belief_ledger: object | None
    _medical_beliefs_enabled: bool
    _commons_governance_ledger: object | None
    _commons_governance_stock_ids: tuple[EntityId, ...] | None
    _overexploitation_inference_enabled: bool

    __slots__ = (
        "_acceptance_window_ticks",
        "_accounting_ledger_mode",
        "_accounting_ledger_policy",
        "_artifact_interpretation_mode",
        "_borders_mode",
        "_borders_policy",
        "_bounded_experimentation_caps",
        "_care_action_policy",
        "_caregiving_cognition_mode",
        "_cognitive_budget_mode",
        "_cognitive_budget_policy",
        "_collective_decision_mode",
        "_collective_decision_policy",
        "_collective_projects_active",
        "_commitment_horizon_ticks",
        "_commons_governance_ledger",
        "_commons_governance_stock_ids",
        "_communication_strategy_mode",
        "_communication_strategy_policy",
        "_competence_policy",
        "_competing_theory_enabled",
        "_competing_theory_ledger",
        "_consolidation_mode",
        "_consolidation_policy",
        "_consolidation_selector",
        "_counterfactual_fallback",
        "_counterfactual_llm_calls",
        "_counterfactual_mode",
        "_counterfactual_policy",
        "_counterfactual_skipped",
        "_counterfactual_state",
        "_counterfactual_suppressed",
        "_credit_relationship_mode",
        "_credit_relationship_policy",
        "_cultural_features_spec",
        "_cultural_narrative_mode",
        "_cultural_narrative_policy",
        "_deferred_dissonance",
        "_developmental_entity_learning_rates",
        "_developmental_learning_spec",
        "_developmental_mid_run_admit",
        "_developmental_stage_learning_rates",
        "_diplomacy_mode",
        "_diplomacy_policy",
        "_dispute_mode",
        "_dispute_policy",
        "_durable_records_active",
        "_emotional_state",
        "_epistemic_policy",
        "_evidence_mode",
        "_evidence_policy",
        "_experiment_ledger",
        "_formal_rule_mode",
        "_formal_rule_policy",
        "_futures",
        "_generational_narratives_spec",
        "_goal_manager",
        "_group_formation_mode",
        "_group_formation_policy",
        "_identity_mode",
        "_institution_concept_mode",
        "_institution_concept_policy",
        "_institutional_decay_mode",
        "_institutional_decay_policy",
        "_institutional_memory_mode",
        "_institutional_memory_policy",
        "_intention",
        "_knowledge_genealogy_seed_material",
        "_knowledge_genealogy_spec",
        "_knowledge_repositories_active",
        "_last_cognitive_budget_audit",
        "_last_counterfactual_scenarios",
        "_last_cultural_feature_audits",
        "_last_developmental_audits",
        "_last_mentorship_audits",
        "_last_practical_knowledge_audits",
        "_market_institution_mode",
        "_market_institution_policy",
        "_max_open_interpretations",
        "_measurement_enabled",
        "_measurement_ledger",
        "_mediation_mode",
        "_mediation_policy",
        "_medical_belief_ledger",
        "_medical_beliefs_enabled",
        "_memory",
        "_memory_updates",
        "_mentorship_spec",
        "_migration_displacement_mode",
        "_migration_displacement_policy",
        "_motivation",
        "_office_concept_policy",
        "_office_succession_mode",
        "_organization_agency_policy",
        "_organization_concept_mode",
        "_organization_concept_policy",
        "_organization_operation_policy",
        "_organized_conflict_mode",
        "_organized_conflict_policy",
        "_overexploitation_inference_enabled",
        "_perception",
        "_planner",
        "_possession_succession_active",
        "_prepared_accounting_ledger",
        "_prepared_borders",
        "_prepared_credit_relationships",
        "_prepared_diplomacy",
        "_prepared_disputes",
        "_prepared_emergent_prices",
        "_prepared_evidence",
        "_prepared_formal_rules",
        "_prepared_institutional_decay",
        "_prepared_market_institutions",
        "_prepared_migration_displacement",
        "_prepared_migration_displacement_biases",
        "_prepared_organization_agency",
        "_prepared_organization_concepts",
        "_prepared_organization_operations",
        "_prepared_organized_conflict",
        "_prepared_representation",
        "_price_expectation_mode",
        "_price_expectation_policy",
        "_production_allow_provider",
        "_production_knowledge_mode",
        "_prospective_policy",
        "_public_goods_active",
        "_reflection_mode",
        "_reflection_policy",
        "_reflection_selector",
        "_regional_migration_cognition_mode",
        "_regional_migration_hop_limit",
        "_replication_ledger",
        "_representation_mode",
        "_representation_policy",
        "_reputation_mode",
        "_reputation_policy",
        "_resource_exchange_profile_active",
        "_routed_task_provider",
        "_routed_tasks",
        "_scientific_hypotheses_mode",
        "_scientific_model_enabled",
        "_scientific_model_ledger",
        "_self_state",
        "_semantic_naming_mode",
        "_semantic_naming_policy",
        "_situation",
        "_skill_learning_mode",
        "_social_convention_mode",
        "_social_convention_policy",
        "_social_norm_mode",
        "_social_norm_policy",
        "_structured_commitments_active",
        "_subjective_valuation_active",
        "_subjective_valuation_horizon",
        "_subjective_valuation_max_bundle",
        "_supply_chains_active",
        "_symbolic_language_mode",
        "_symbolic_language_policy",
        "_symbolic_translation_applications",
        "_teaching_mode",
        "_teaching_policy",
        "_territorial_claim_mode",
        "_territorial_claim_policy",
        "_theory_of_mind_mode",
        "_theory_of_mind_policy",
        "_tick_budget_ledger",
        "_translation_mode",
        "_translation_policy",
        "_world_model_mode",
        "_world_model_policy",
        "_world_model_provider",
    )

    def __init__(
        self,
        *,
        perception: PerceptionInterpreter,
        memory: MemoryRetriever,
        situation: SituationModeler,
        self_state: SelfStateProjector,
        goal_manager: GoalManager,
        emotional_state: EmotionalStateAppraiser,
        futures: FutureImagination,
        motivation: MotivationEvaluator,
        intention: IntentionSelector,
        planner: Planner,
        memory_updates: MemoryUpdateHook,
        consolidation_mode: object | None = None,
        consolidation_policy: object | None = None,
        consolidation_selector: object | None = None,
        reflection_mode: object | None = None,
        reflection_policy: object | None = None,
        reflection_selector: object | None = None,
        identity_mode: object | None = None,
        world_model_mode: object | None = None,
        world_model_policy: object | None = None,
        world_model_provider: object | None = None,
        routed_task_provider: object | None = None,
        routed_tasks: frozenset[object] = frozenset(),
        theory_of_mind_mode: object | None = None,
        theory_of_mind_policy: object | None = None,
        epistemic_policy: object | None = None,
        prospective_policy: object | None = None,
        counterfactual_mode: object | None = None,
        counterfactual_policy: object | None = None,
        communication_strategy_mode: object | None = None,
        communication_strategy_policy: object | None = None,
        reputation_mode: object | None = None,
        reputation_policy: object | None = None,
        skill_learning_mode: object | None = None,
        competence_belief_policy: object | None = None,
        teaching_interaction_mode: object | None = None,
        teaching_claim_policy: object | None = None,
        caregiving_cognition_mode: str | None = None,
        care_action_policy: object | None = None,
        developmental_learning_spec: object | None = None,
        developmental_stage_learning_rates: object | None = None,
        mentorship_spec: object | None = None,
        cultural_features_spec: object | None = None,
        generational_narratives_spec: object | None = None,
        durable_records_active: bool = False,
        knowledge_repositories_active: bool = False,
        possession_succession_active: bool = False,
        structured_commitments_active: bool = False,
        max_open_interpretations: int | None = None,
        commitment_horizon_ticks: int = 8,
        subjective_valuation_active: bool = False,
        horizon_ticks: int = 8,
        max_bundle: int = 8,
        resource_exchange_profile_active: bool = False,
        acceptance_window_ticks: int = 32,
        collective_projects_active: bool = False,
        public_goods_active: bool = False,
        knowledge_genealogy_spec: object | None = None,
        knowledge_genealogy_seed_material: object | None = None,
        bounded_experimentation_spec: object | None = None,
        measurement_enabled: bool = False,
        medical_beliefs_enabled: bool = False,
        commons_governance_stock_ids: object | None = None,
        overexploitation_inference_enabled: bool = False,
        territorial_claim_mode: object | None = None,
        territorial_claim_policy: object | None = None,
        borders_mode: object | None = None,
        borders_policy: object | None = None,
        migration_displacement_mode: object | None = None,
        migration_displacement_policy: object | None = None,
        group_formation_mode: object | None = None,
        group_formation_policy: object | None = None,
        social_norm_mode: object | None = None,
        social_norm_policy: object | None = None,
        social_convention_mode: object | None = None,
        social_convention_policy: object | None = None,
        artifact_interpretation_mode: object | None = None,
        semantic_naming_mode: object | None = None,
        semantic_naming_policy: object | None = None,
        symbolic_language_mode: object | None = None,
        symbolic_language_policy: object | None = None,
        translation_mode: object | None = None,
        translation_policy: object | None = None,
        institution_concept_mode: object | None = None,
        institution_concept_policy: object | None = None,
        office_succession_mode: object | None = None,
        office_concept_policy: object | None = None,
        organization_concept_mode: object | None = None,
        organization_concept_policy: object | None = None,
        organization_operation_policy: object | None = None,
        organization_agency_policy: object | None = None,
        market_institution_mode: object | None = None,
        market_institution_policy: object | None = None,
        price_expectation_mode: object | None = None,
        price_expectation_policy: object | None = None,
        credit_relationship_mode: object | None = None,
        credit_relationship_policy: object | None = None,
        accounting_ledger_mode: object | None = None,
        accounting_ledger_policy: object | None = None,
        formal_rule_mode: object | None = None,
        formal_rule_policy: object | None = None,
        scientific_hypotheses_mode: object | None = None,
        dispute_mode: object | None = None,
        dispute_policy: object | None = None,
        evidence_mode: object | None = None,
        evidence_policy: object | None = None,
        representation_mode: object | None = None,
        representation_policy: object | None = None,
        diplomacy_mode: object | None = None,
        diplomacy_policy: object | None = None,
        organized_conflict_mode: object | None = None,
        organized_conflict_policy: object | None = None,
        collective_decision_mode: object | None = None,
        collective_decision_policy: object | None = None,
        mediation_mode: object | None = None,
        mediation_policy: object | None = None,
        institutional_memory_mode: object | None = None,
        institutional_memory_policy: object | None = None,
        institutional_decay_mode: object | None = None,
        institutional_decay_policy: object | None = None,
        cultural_narrative_mode: object | None = None,
        cultural_narrative_policy: object | None = None,
        cognitive_budget_mode: object | None = None,
        cognitive_budget_policy: object | None = None,
        production_knowledge_mode: object | None = None,
        production_allow_provider: bool = False,
        supply_chains_active: bool = False,
        regional_migration_cognition_mode: str | None = None,
        regional_migration_hop_limit: int = 1,
    ) -> None:
        self._perception = perception
        self._memory = memory
        self._situation = situation
        self._self_state = self_state
        self._goal_manager = goal_manager
        self._emotional_state = emotional_state
        self._futures = futures
        self._motivation = motivation
        self._intention = intention
        self._planner = planner
        self._memory_updates = memory_updates
        from agents.cognition.configuration import CognitionConsolidationMode

        mode = (
            CognitionConsolidationMode.DISABLED
            if consolidation_mode is None
            else consolidation_mode
        )
        if type(mode) is not CognitionConsolidationMode:
            raise TypeError("consolidation_mode must be CognitionConsolidationMode")
        self._consolidation_mode = mode
        self._consolidation_policy = consolidation_policy
        self._consolidation_selector = consolidation_selector
        from agents.cognition.configuration import CognitionReflectionMode

        reflection = (
            CognitionReflectionMode.DISABLED
            if reflection_mode is None
            else reflection_mode
        )
        if type(reflection) is not CognitionReflectionMode:
            raise TypeError("reflection_mode must be CognitionReflectionMode")
        self._reflection_mode = reflection
        self._reflection_policy = cast("ReflectionPolicy | None", reflection_policy)
        self._reflection_selector = reflection_selector
        if routed_tasks is None or not isinstance(routed_tasks, frozenset):
            raise TypeError("routed_tasks must be a frozenset")
        self._routed_task_provider = routed_task_provider
        self._routed_tasks = routed_tasks
        from agents.cognition.configuration import CognitionIdentityMode

        identity = (
            CognitionIdentityMode.PASSTHROUGH
            if identity_mode is None
            else identity_mode
        )
        if type(identity) is not CognitionIdentityMode:
            raise TypeError("identity_mode must be CognitionIdentityMode")
        self._identity_mode = identity
        from agents.cognition.configuration import CognitionWorldModelMode
        from agents.cognition.world_model import WorldModelPolicy

        world_mode = (
            CognitionWorldModelMode.PASSTHROUGH
            if world_model_mode is None
            else world_model_mode
        )
        if type(world_mode) is not CognitionWorldModelMode:
            raise TypeError("world_model_mode must be CognitionWorldModelMode")
        if world_model_policy is None:
            policy = None
        elif type(world_model_policy) is not WorldModelPolicy:
            raise TypeError("world_model_policy must be WorldModelPolicy")
        else:
            policy = world_model_policy
        self._world_model_mode = world_mode
        self._world_model_policy = policy
        self._world_model_provider = world_model_provider
        from agents.cognition.configuration import CognitionTheoryOfMindMode
        from agents.cognition.theory_of_mind import TheoryOfMindPolicy

        mind_mode = (
            CognitionTheoryOfMindMode.PASSTHROUGH
            if theory_of_mind_mode is None
            else theory_of_mind_mode
        )
        if type(mind_mode) is not CognitionTheoryOfMindMode:
            raise TypeError("theory_of_mind_mode must be CognitionTheoryOfMindMode")
        if theory_of_mind_policy is None:
            mind_policy = None
        elif type(theory_of_mind_policy) is not TheoryOfMindPolicy:
            raise TypeError("theory_of_mind_policy must be TheoryOfMindPolicy")
        else:
            mind_policy = theory_of_mind_policy
        self._theory_of_mind_mode = mind_mode
        self._theory_of_mind_policy = mind_policy
        if epistemic_policy is not None:
            from agents.cognition.epistemic import EpistemicPolicy

            if type(epistemic_policy) is not EpistemicPolicy:
                raise TypeError("epistemic_policy must be EpistemicPolicy")
        self._epistemic_policy = epistemic_policy
        if prospective_policy is not None:
            from agents.cognition.prospective import ProspectivePolicy

            if type(prospective_policy) is not ProspectivePolicy:
                raise TypeError("prospective_policy must be ProspectivePolicy")
        self._prospective_policy = prospective_policy
        from agents.cognition.configuration import CognitionCounterfactualMode

        counterfactual = (
            CognitionCounterfactualMode.DISABLED
            if counterfactual_mode is None
            else counterfactual_mode
        )
        if type(counterfactual) is not CognitionCounterfactualMode:
            raise TypeError("counterfactual_mode must be CognitionCounterfactualMode")
        if counterfactual_policy is not None:
            from agents.cognition.counterfactual import CounterfactualPolicy

            if type(counterfactual_policy) is not CounterfactualPolicy:
                raise TypeError("counterfactual_policy must be CounterfactualPolicy")
        self._counterfactual_mode = counterfactual
        self._counterfactual_policy = counterfactual_policy
        self._last_counterfactual_scenarios: tuple[object, ...] = ()
        from agents.cognition.counterfactual import CounterfactualState

        self._counterfactual_state = CounterfactualState()
        self._counterfactual_skipped = 0
        self._counterfactual_fallback = False
        self._counterfactual_llm_calls = 0
        self._counterfactual_suppressed = False
        from agents.cognition.communication_strategy import CommunicationStrategyPolicy
        from agents.cognition.configuration import CognitionCommunicationStrategyMode

        message_mode = (
            CognitionCommunicationStrategyMode.DISABLED
            if communication_strategy_mode is None
            else communication_strategy_mode
        )
        if type(message_mode) is not CognitionCommunicationStrategyMode:
            raise TypeError(
                "communication_strategy_mode must be CognitionCommunicationStrategyMode"
            )
        if message_mode is CognitionCommunicationStrategyMode.DISABLED:
            message_policy = None
        elif communication_strategy_policy is None:
            from agents.cognition.communication_strategy import (
                default_communication_strategy_policy,
            )

            message_policy = default_communication_strategy_policy()
        elif type(communication_strategy_policy) is not CommunicationStrategyPolicy:
            raise TypeError(
                "communication_strategy_policy must be CommunicationStrategyPolicy"
            )
        else:
            message_policy = communication_strategy_policy
        self._communication_strategy_mode = message_mode
        self._communication_strategy_policy = message_policy
        from agents.cognition.configuration import CognitionReputationMode
        from agents.cognition.reputation import ReputationFormationPolicy

        reputation = (
            CognitionReputationMode.DISABLED
            if reputation_mode is None
            else reputation_mode
        )
        if type(reputation) is not CognitionReputationMode:
            raise TypeError("reputation_mode must be CognitionReputationMode")
        if reputation is CognitionReputationMode.DISABLED:
            reputation_policy = None
        elif reputation_policy is None:
            from agents.cognition.reputation import default_reputation_policy

            reputation_policy = default_reputation_policy()
        elif type(reputation_policy) is not ReputationFormationPolicy:
            raise TypeError("reputation_policy must be ReputationFormationPolicy")
        self._reputation_mode = reputation
        self._reputation_policy = reputation_policy
        from agents.cognition.configuration import CognitionTerritorialClaimMode
        from agents.cognition.territorial import TerritorialClaimPolicy

        territorial = (
            CognitionTerritorialClaimMode.DISABLED
            if territorial_claim_mode is None
            else territorial_claim_mode
        )
        if type(territorial) is not CognitionTerritorialClaimMode:
            raise TypeError(
                "territorial_claim_mode must be CognitionTerritorialClaimMode"
            )
        if territorial is CognitionTerritorialClaimMode.DISABLED:
            territorial_policy = None
        elif territorial_claim_policy is None:
            from agents.cognition.territorial import default_territorial_claim_policy

            territorial_policy = default_territorial_claim_policy()
        elif type(territorial_claim_policy) is not TerritorialClaimPolicy:
            raise TypeError("territorial_claim_policy must be TerritorialClaimPolicy")
        else:
            territorial_policy = territorial_claim_policy
        self._territorial_claim_mode = territorial
        self._territorial_claim_policy = territorial_policy
        from agents.cognition.borders import BordersPolicy
        from agents.cognition.configuration import CognitionBordersMode

        borders = (
            CognitionBordersMode.DISABLED if borders_mode is None else borders_mode
        )
        if type(borders) is not CognitionBordersMode:
            raise TypeError("borders_mode must be CognitionBordersMode")
        if borders is CognitionBordersMode.DISABLED:
            borders_policy = None
        elif borders_policy is None:
            from agents.cognition.borders import default_borders_policy

            borders_policy = default_borders_policy()
        elif type(borders_policy) is not BordersPolicy:
            raise TypeError("borders_policy must be BordersPolicy")
        self._borders_mode = borders
        self._borders_policy = borders_policy
        from agents.cognition.configuration import (
            CognitionMigrationDisplacementMode,
        )
        from agents.cognition.migration_displacement import (
            MigrationDisplacementPolicy,
            default_migration_displacement_policy,
        )

        migration_displacement = (
            CognitionMigrationDisplacementMode.DISABLED
            if migration_displacement_mode is None
            else migration_displacement_mode
        )
        if type(migration_displacement) is not CognitionMigrationDisplacementMode:
            raise TypeError(
                "migration_displacement_mode must be CognitionMigrationDisplacementMode"
            )
        if migration_displacement is CognitionMigrationDisplacementMode.DISABLED:
            migration_displacement_policy = None
        elif migration_displacement_policy is None:
            migration_displacement_policy = default_migration_displacement_policy()
        elif type(migration_displacement_policy) is not MigrationDisplacementPolicy:
            raise TypeError(
                "migration_displacement_policy must be MigrationDisplacementPolicy"
            )
        self._migration_displacement_mode = migration_displacement
        self._migration_displacement_policy = migration_displacement_policy
        from agents.cognition.configuration import CognitionGroupFormationMode
        from agents.cognition.group_formation import GroupFormationPolicy

        grouped = (
            CognitionGroupFormationMode.DISABLED
            if group_formation_mode is None
            else group_formation_mode
        )
        if type(grouped) is not CognitionGroupFormationMode:
            raise TypeError("group_formation_mode must be CognitionGroupFormationMode")
        if grouped is CognitionGroupFormationMode.DISABLED:
            group_policy = None
        elif group_formation_policy is None:
            from agents.cognition.group_formation import default_group_formation_policy

            group_policy = default_group_formation_policy()
        elif type(group_formation_policy) is not GroupFormationPolicy:
            raise TypeError("group_formation_policy must be GroupFormationPolicy")
        else:
            group_policy = group_formation_policy
        self._group_formation_mode = grouped
        self._group_formation_policy = group_policy
        from agents.cognition.configuration import CognitionSocialNormMode
        from agents.cognition.social_norms import SocialNormPolicy

        normed = (
            CognitionSocialNormMode.DISABLED
            if social_norm_mode is None
            else social_norm_mode
        )
        if type(normed) is not CognitionSocialNormMode:
            raise TypeError("social_norm_mode must be CognitionSocialNormMode")
        if normed is CognitionSocialNormMode.DISABLED:
            norm_policy = None
        elif social_norm_policy is None:
            from agents.cognition.social_norms import default_social_norm_policy

            norm_policy = default_social_norm_policy()
        elif type(social_norm_policy) is not SocialNormPolicy:
            raise TypeError("social_norm_policy must be SocialNormPolicy")
        else:
            norm_policy = social_norm_policy
        self._social_norm_mode = normed
        self._social_norm_policy = norm_policy
        from agents.cognition.configuration import CognitionSocialConventionMode
        from agents.cognition.social_conventions import SocialConventionPolicy

        conventioned = (
            CognitionSocialConventionMode.DISABLED
            if social_convention_mode is None
            else social_convention_mode
        )
        if type(conventioned) is not CognitionSocialConventionMode:
            raise TypeError(
                "social_convention_mode must be CognitionSocialConventionMode"
            )
        if conventioned is CognitionSocialConventionMode.DISABLED:
            convention_policy = None
        elif social_convention_policy is None:
            from agents.cognition.social_conventions import (
                default_social_convention_policy,
            )

            convention_policy = default_social_convention_policy()
        elif type(social_convention_policy) is not SocialConventionPolicy:
            raise TypeError("social_convention_policy must be SocialConventionPolicy")
        else:
            convention_policy = social_convention_policy
        self._social_convention_mode = conventioned
        self._social_convention_policy = convention_policy
        from agents.cognition.artifacts import ArtifactInterpretationMode

        artifact_mode = (
            ArtifactInterpretationMode.DISABLED
            if artifact_interpretation_mode is None
            else artifact_interpretation_mode
        )
        if type(artifact_mode) is not ArtifactInterpretationMode:
            raise TypeError(
                "artifact_interpretation_mode must be ArtifactInterpretationMode"
            )
        self._artifact_interpretation_mode = artifact_mode
        from agents.cognition.configuration import CognitionSemanticNamingMode
        from agents.cognition.semantic_naming import SemanticNamingPolicy

        naming_mode = (
            CognitionSemanticNamingMode.DISABLED
            if semantic_naming_mode is None
            else semantic_naming_mode
        )
        if type(naming_mode) is not CognitionSemanticNamingMode:
            raise TypeError("semantic_naming_mode must be CognitionSemanticNamingMode")
        if naming_mode is CognitionSemanticNamingMode.DISABLED:
            naming_policy = None
        elif semantic_naming_policy is None:
            from agents.cognition.semantic_naming import default_semantic_naming_policy

            naming_policy = default_semantic_naming_policy()
        elif type(semantic_naming_policy) is not SemanticNamingPolicy:
            raise TypeError("semantic_naming_policy must be SemanticNamingPolicy")
        else:
            naming_policy = semantic_naming_policy
        self._semantic_naming_mode = naming_mode
        self._semantic_naming_policy = naming_policy
        from agents.cognition.configuration import CognitionSymbolicLanguageMode
        from agents.cognition.symbolic_language import SymbolicLanguagePolicy

        symbolic_mode = (
            CognitionSymbolicLanguageMode.DISABLED
            if symbolic_language_mode is None
            else symbolic_language_mode
        )
        if type(symbolic_mode) is not CognitionSymbolicLanguageMode:
            raise TypeError(
                "symbolic_language_mode must be CognitionSymbolicLanguageMode"
            )
        if symbolic_mode is CognitionSymbolicLanguageMode.DISABLED:
            symbolic_policy = None
        elif symbolic_language_policy is None:
            from agents.cognition.symbolic_language import (
                default_symbolic_language_policy,
            )

            symbolic_policy = default_symbolic_language_policy()
        elif type(symbolic_language_policy) is not SymbolicLanguagePolicy:
            raise TypeError("symbolic_language_policy must be SymbolicLanguagePolicy")
        else:
            symbolic_policy = symbolic_language_policy
        self._symbolic_language_mode = symbolic_mode
        self._symbolic_language_policy = symbolic_policy
        from agents.cognition.configuration import CognitionTranslationMode
        from agents.cognition.translation import TranslationPolicy

        translation_mode_value = (
            CognitionTranslationMode.DISABLED
            if translation_mode is None
            else translation_mode
        )
        if type(translation_mode_value) is not CognitionTranslationMode:
            raise TypeError("translation_mode must be CognitionTranslationMode")
        if translation_mode_value is CognitionTranslationMode.DISABLED:
            translation_policy = None
        elif translation_policy is None:
            from agents.cognition.translation import default_translation_policy

            translation_policy = default_translation_policy()
        elif type(translation_policy) is not TranslationPolicy:
            raise TypeError("translation_policy must be TranslationPolicy")
        self._translation_mode = translation_mode_value
        self._translation_policy = translation_policy
        self._symbolic_translation_applications: list[dict[str, object]] = []
        from agents.cognition.configuration import CognitionInstitutionConceptMode
        from agents.cognition.institution_concepts import InstitutionConceptPolicy

        institution_mode = (
            CognitionInstitutionConceptMode.DISABLED
            if institution_concept_mode is None
            else institution_concept_mode
        )
        if type(institution_mode) is not CognitionInstitutionConceptMode:
            raise TypeError(
                "institution_concept_mode must be CognitionInstitutionConceptMode"
            )
        if institution_mode is CognitionInstitutionConceptMode.DISABLED:
            institution_concept_policy = None
        elif institution_concept_policy is None:
            from agents.cognition.institution_concepts import (
                default_institution_concept_policy,
            )

            institution_concept_policy = default_institution_concept_policy()
        elif type(institution_concept_policy) is not InstitutionConceptPolicy:
            raise TypeError(
                "institution_concept_policy must be InstitutionConceptPolicy"
            )
        self._institution_concept_mode = institution_mode
        self._institution_concept_policy = institution_concept_policy
        from agents.cognition.configuration import CognitionOfficeSuccessionMode
        from agents.cognition.offices import OfficeConceptPolicy

        office_mode = (
            CognitionOfficeSuccessionMode.DISABLED
            if office_succession_mode is None
            else office_succession_mode
        )
        if type(office_mode) is not CognitionOfficeSuccessionMode:
            raise TypeError(
                "office_succession_mode must be CognitionOfficeSuccessionMode"
            )
        if office_mode is CognitionOfficeSuccessionMode.DISABLED:
            office_concept_policy = None
        elif office_concept_policy is None:
            from agents.cognition.offices import default_office_concept_policy

            office_concept_policy = default_office_concept_policy()
        elif type(office_concept_policy) is not OfficeConceptPolicy:
            raise TypeError("office_concept_policy must be OfficeConceptPolicy")
        self._office_succession_mode = office_mode
        self._office_concept_policy = office_concept_policy
        from agents.cognition.configuration import CognitionOrganizationMode
        from agents.cognition.organization_agency import (
            OrganizationAgencyPolicy,
            default_organization_agency_policy,
        )
        from agents.cognition.organization_concepts import (
            OrganizationConceptPolicy,
            default_organization_concept_policy,
        )
        from agents.cognition.organization_operations import (
            OrganizationOperationPolicy,
            default_organization_operation_policy,
        )

        organization_mode = (
            CognitionOrganizationMode.DISABLED
            if organization_concept_mode is None
            else organization_concept_mode
        )
        if type(organization_mode) is not CognitionOrganizationMode:
            raise TypeError(
                "organization_concept_mode must be CognitionOrganizationMode"
            )
        if organization_mode is CognitionOrganizationMode.DISABLED:
            organization_concept_policy = None
            organization_operation_policy = None
            organization_agency_policy = None
        else:
            if organization_concept_policy is None:
                organization_concept_policy = default_organization_concept_policy()
            elif type(organization_concept_policy) is not OrganizationConceptPolicy:
                raise TypeError(
                    "organization_concept_policy must be OrganizationConceptPolicy"
                )
            if organization_operation_policy is None:
                organization_operation_policy = default_organization_operation_policy()
            elif type(organization_operation_policy) is not OrganizationOperationPolicy:
                raise TypeError(
                    "organization_operation_policy must be OrganizationOperationPolicy"
                )
            if organization_agency_policy is None:
                organization_agency_policy = default_organization_agency_policy()
            elif type(organization_agency_policy) is not OrganizationAgencyPolicy:
                raise TypeError(
                    "organization_agency_policy must be OrganizationAgencyPolicy"
                )
        self._organization_concept_mode = organization_mode
        self._organization_concept_policy = organization_concept_policy
        self._organization_operation_policy = organization_operation_policy
        self._organization_agency_policy = organization_agency_policy
        self._prepared_organization_concepts: object | None = None
        self._prepared_organization_agency: object | None = None
        self._prepared_organization_operations: object | None = None
        from agents.cognition.configuration import CognitionMarketMode
        from agents.cognition.market_institutions import (
            MarketInstitutionPolicy,
            default_market_institution_policy,
        )

        market_mode = (
            CognitionMarketMode.DISABLED
            if market_institution_mode is None
            else market_institution_mode
        )
        if type(market_mode) is not CognitionMarketMode:
            raise TypeError("market_institution_mode must be CognitionMarketMode")
        if market_mode is CognitionMarketMode.DISABLED:
            market_policy = None
        else:
            if market_institution_policy is None:
                market_policy = default_market_institution_policy()
            elif type(market_institution_policy) is not MarketInstitutionPolicy:
                raise TypeError(
                    "market_institution_policy must be MarketInstitutionPolicy"
                )
            else:
                market_policy = market_institution_policy
        self._market_institution_mode = market_mode
        self._market_institution_policy = market_policy
        self._prepared_market_institutions: object | None = None
        from agents.cognition.configuration import CognitionPriceMode
        from agents.cognition.emergent_prices import (
            EmergentPricePolicy,
            default_emergent_price_policy,
        )

        price_mode = (
            CognitionPriceMode.DISABLED
            if price_expectation_mode is None
            else price_expectation_mode
        )
        if type(price_mode) is not CognitionPriceMode:
            raise TypeError("price_expectation_mode must be CognitionPriceMode")
        if price_mode is CognitionPriceMode.DISABLED:
            price_policy = None
        elif price_expectation_policy is None:
            price_policy = default_emergent_price_policy()
        elif type(price_expectation_policy) is not EmergentPricePolicy:
            raise TypeError(
                "price_expectation_policy must be EmergentPricePolicy or None"
            )
        else:
            price_policy = price_expectation_policy
        self._price_expectation_mode = price_mode
        self._price_expectation_policy = price_policy
        self._prepared_emergent_prices: object | None = None
        from agents.cognition.configuration import CognitionCreditMode
        from agents.cognition.credit_relationships import (
            CreditRelationshipPolicy,
            default_credit_relationship_policy,
        )

        credit_mode = (
            CognitionCreditMode.DISABLED
            if credit_relationship_mode is None
            else credit_relationship_mode
        )
        if type(credit_mode) is not CognitionCreditMode:
            raise TypeError("credit_relationship_mode must be CognitionCreditMode")
        if credit_mode is CognitionCreditMode.DISABLED:
            credit_policy = None
        elif credit_relationship_policy is None:
            credit_policy = default_credit_relationship_policy()
        elif type(credit_relationship_policy) is not CreditRelationshipPolicy:
            raise TypeError(
                "credit_relationship_policy must be CreditRelationshipPolicy or None"
            )
        else:
            credit_policy = credit_relationship_policy
        self._credit_relationship_mode = credit_mode
        self._credit_relationship_policy = credit_policy
        self._prepared_credit_relationships: object | None = None
        from agents.cognition.accounting_ledgers import (
            AccountingLedgerPolicy,
            default_accounting_ledger_policy,
        )
        from agents.cognition.configuration import CognitionAccountingLedgerMode

        accounting_mode = (
            CognitionAccountingLedgerMode.DISABLED
            if accounting_ledger_mode is None
            else accounting_ledger_mode
        )
        if type(accounting_mode) is not CognitionAccountingLedgerMode:
            raise TypeError(
                "accounting_ledger_mode must be CognitionAccountingLedgerMode"
            )
        if accounting_mode is CognitionAccountingLedgerMode.DISABLED:
            accounting_policy = None
        elif accounting_ledger_policy is None:
            accounting_policy = default_accounting_ledger_policy()
        elif type(accounting_ledger_policy) is not AccountingLedgerPolicy:
            raise TypeError(
                "accounting_ledger_policy must be AccountingLedgerPolicy or None"
            )
        else:
            accounting_policy = accounting_ledger_policy
        self._accounting_ledger_mode = accounting_mode
        self._accounting_ledger_policy = accounting_policy
        self._prepared_accounting_ledger: object | None = None
        from agents.cognition.configuration import CognitionFormalRuleMode
        from agents.cognition.formal_rules import (
            FormalRulePolicy,
            default_formal_rule_policy,
        )

        formal_mode = (
            CognitionFormalRuleMode.DISABLED
            if formal_rule_mode is None
            else formal_rule_mode
        )
        if type(formal_mode) is not CognitionFormalRuleMode:
            raise TypeError("formal_rule_mode must be CognitionFormalRuleMode")
        if formal_mode is CognitionFormalRuleMode.DISABLED:
            formal_rule_policy = None
        elif formal_rule_policy is None:
            formal_rule_policy = default_formal_rule_policy()
        elif type(formal_rule_policy) is not FormalRulePolicy:
            raise TypeError("formal_rule_policy must be FormalRulePolicy")
        self._formal_rule_mode = formal_mode
        self._formal_rule_policy = formal_rule_policy
        self._prepared_formal_rules: object | None = None
        from agents.cognition.configuration import (
            CognitionScientificHypothesesMode,
        )

        scientific_mode = (
            CognitionScientificHypothesesMode.DISABLED
            if scientific_hypotheses_mode is None
            else scientific_hypotheses_mode
        )
        if type(scientific_mode) is not CognitionScientificHypothesesMode:
            raise TypeError(
                "scientific_hypotheses_mode must be CognitionScientificHypothesesMode"
            )
        self._scientific_hypotheses_mode = scientific_mode
        self._scientific_model_ledger: object | None = None
        self._scientific_model_enabled = (
            scientific_mode is not CognitionScientificHypothesesMode.DISABLED
        )
        self._competing_theory_ledger: object | None = None
        self._competing_theory_enabled = self._scientific_model_enabled
        self._measurement_ledger = None
        self._measurement_enabled = False
        self._medical_belief_ledger = None
        self._medical_beliefs_enabled = False
        if type(medical_beliefs_enabled) is not bool:
            raise TypeError("medical_beliefs_enabled must be bool")
        self._medical_beliefs_enabled = medical_beliefs_enabled
        self._commons_governance_ledger = None
        self._commons_governance_stock_ids = None
        if commons_governance_stock_ids is not None:
            from world.identifiers import EntityId

            if isinstance(commons_governance_stock_ids, (str, bytes)) or not isinstance(
                commons_governance_stock_ids, (tuple, list)
            ):
                raise TypeError(
                    "commons_governance_stock_ids must be a sequence of EntityId"
                )
            stocks: list[EntityId] = []
            for index, stock_id in enumerate(commons_governance_stock_ids):
                if type(stock_id) is not EntityId:
                    raise TypeError(
                        f"commons_governance_stock_ids[{index}] must be EntityId"
                    )
                stocks.append(stock_id)
            self._commons_governance_stock_ids = tuple(stocks)
            _LOG.debug(
                "commons_governance_loop_bound reason_code=stock_selector count=%s",
                len(stocks),
            )
        if type(overexploitation_inference_enabled) is not bool:
            raise TypeError("overexploitation_inference_enabled must be bool")
        self._overexploitation_inference_enabled = overexploitation_inference_enabled
        from agents.cognition.configuration import CognitionDisputeMode
        from agents.cognition.legal_disputes import (
            DisputePolicy,
            default_dispute_policy,
        )

        dispute = (
            CognitionDisputeMode.DISABLED if dispute_mode is None else dispute_mode
        )
        if type(dispute) is not CognitionDisputeMode:
            raise TypeError("dispute_mode must be CognitionDisputeMode")
        if dispute is CognitionDisputeMode.DISABLED:
            dispute_policy = None
        elif dispute_policy is None:
            dispute_policy = default_dispute_policy()
        elif type(dispute_policy) is not DisputePolicy:
            raise TypeError("dispute_policy must be DisputePolicy")
        self._dispute_mode = dispute
        self._dispute_policy = dispute_policy
        self._prepared_disputes: object | None = None
        from agents.cognition.configuration import CognitionEvidenceMode
        from agents.cognition.evidence_testimony import (
            EVIDENCE_TESTIMONY_POLICY_VERSION,
            EvidencePolicy,
            default_evidence_policy,
        )

        evidence = (
            CognitionEvidenceMode.DISABLED if evidence_mode is None else evidence_mode
        )
        if type(evidence) is not CognitionEvidenceMode:
            raise TypeError("evidence_mode must be CognitionEvidenceMode")
        if evidence is CognitionEvidenceMode.DISABLED:
            evidence_policy = None
        elif evidence_policy is None:
            evidence_policy = default_evidence_policy()
        elif type(evidence_policy) is not EvidencePolicy:
            raise TypeError("evidence_policy must be EvidencePolicy")
        elif evidence_policy.version != EVIDENCE_TESTIMONY_POLICY_VERSION:
            raise ValueError("unsupported evidence_policy version")
        self._evidence_mode = evidence
        self._evidence_policy = evidence_policy
        self._prepared_evidence: object | None = None
        from agents.cognition.configuration import CognitionRepresentationMode
        from agents.cognition.delegation_representation import (
            RepresentationPolicy,
            default_representation_policy,
        )

        representation = (
            CognitionRepresentationMode.DISABLED
            if representation_mode is None
            else representation_mode
        )
        if type(representation) is not CognitionRepresentationMode:
            raise TypeError("representation_mode must be CognitionRepresentationMode")
        if representation is CognitionRepresentationMode.DISABLED:
            representation_policy = None
        elif representation_policy is None:
            representation_policy = default_representation_policy()
        elif type(representation_policy) is not RepresentationPolicy:
            raise TypeError("representation_policy must be RepresentationPolicy")
        self._representation_mode = representation
        self._representation_policy = representation_policy
        self._prepared_representation: object | None = None
        from agents.cognition.configuration import CognitionDiplomacyMode
        from agents.cognition.diplomacy import (
            DiplomacyPolicy,
            default_diplomacy_policy,
        )

        diplomacy = (
            CognitionDiplomacyMode.DISABLED
            if diplomacy_mode is None
            else diplomacy_mode
        )
        if type(diplomacy) is not CognitionDiplomacyMode:
            raise TypeError("diplomacy_mode must be CognitionDiplomacyMode")
        if diplomacy is CognitionDiplomacyMode.DISABLED:
            diplomacy_policy = None
        elif diplomacy_policy is None:
            diplomacy_policy = default_diplomacy_policy()
        elif type(diplomacy_policy) is not DiplomacyPolicy:
            raise TypeError("diplomacy_policy must be DiplomacyPolicy")
        self._diplomacy_mode = diplomacy
        self._diplomacy_policy = diplomacy_policy
        self._prepared_diplomacy: object | None = None
        from agents.cognition.configuration import CognitionOrganizedConflictMode
        from agents.cognition.organized_conflict import (
            OrganizedConflictPolicy,
            default_organized_conflict_policy,
        )

        organized_conflict = (
            CognitionOrganizedConflictMode.DISABLED
            if organized_conflict_mode is None
            else organized_conflict_mode
        )
        if type(organized_conflict) is not CognitionOrganizedConflictMode:
            raise TypeError(
                "organized_conflict_mode must be CognitionOrganizedConflictMode"
            )
        if organized_conflict is CognitionOrganizedConflictMode.DISABLED:
            organized_conflict_policy = None
        elif organized_conflict_policy is None:
            organized_conflict_policy = default_organized_conflict_policy()
        elif type(organized_conflict_policy) is not OrganizedConflictPolicy:
            raise TypeError("organized_conflict_policy must be OrganizedConflictPolicy")
        self._organized_conflict_mode = organized_conflict
        self._organized_conflict_policy = organized_conflict_policy
        self._prepared_organized_conflict: object | None = None
        self._prepared_borders: object | None = None
        self._prepared_migration_displacement: object | None = None
        self._prepared_migration_displacement_biases: dict[str, float] = {}
        from agents.cognition.collective_decisions import CollectiveDecisionPolicy
        from agents.cognition.configuration import CognitionCollectiveDecisionMode

        decision_mode = (
            CognitionCollectiveDecisionMode.DISABLED
            if collective_decision_mode is None
            else collective_decision_mode
        )
        if type(decision_mode) is not CognitionCollectiveDecisionMode:
            raise TypeError(
                "collective_decision_mode must be CognitionCollectiveDecisionMode"
            )
        if decision_mode is CognitionCollectiveDecisionMode.DISABLED:
            collective_decision_policy = None
        elif collective_decision_policy is None:
            from agents.cognition.collective_decisions import (
                default_collective_decision_policy,
            )

            collective_decision_policy = default_collective_decision_policy()
        elif type(collective_decision_policy) is not CollectiveDecisionPolicy:
            raise TypeError(
                "collective_decision_policy must be CollectiveDecisionPolicy"
            )
        self._collective_decision_mode = decision_mode
        self._collective_decision_policy = collective_decision_policy
        from agents.cognition.configuration import CognitionMediationMode
        from agents.cognition.mediation import MediationPolicy

        mediation = (
            CognitionMediationMode.DISABLED
            if mediation_mode is None
            else mediation_mode
        )
        if type(mediation) is not CognitionMediationMode:
            raise TypeError("mediation_mode must be CognitionMediationMode")
        if mediation is CognitionMediationMode.DISABLED:
            mediation_policy = None
        elif mediation_policy is None:
            from agents.cognition.mediation import default_mediation_policy

            mediation_policy = default_mediation_policy()
        elif type(mediation_policy) is not MediationPolicy:
            raise TypeError("mediation_policy must be MediationPolicy")
        self._mediation_mode = mediation
        self._mediation_policy = mediation_policy
        from agents.cognition.configuration import CognitionInstitutionalMemoryMode
        from agents.cognition.institutional_memory import InstitutionalMemoryPolicy

        institutional = (
            CognitionInstitutionalMemoryMode.DISABLED
            if institutional_memory_mode is None
            else institutional_memory_mode
        )
        if type(institutional) is not CognitionInstitutionalMemoryMode:
            raise TypeError(
                "institutional_memory_mode must be CognitionInstitutionalMemoryMode"
            )
        if institutional is CognitionInstitutionalMemoryMode.DISABLED:
            institutional_memory_policy = None
        elif institutional_memory_policy is None:
            from agents.cognition.institutional_memory import (
                default_institutional_memory_policy,
            )

            institutional_memory_policy = default_institutional_memory_policy()
        elif type(institutional_memory_policy) is not InstitutionalMemoryPolicy:
            raise TypeError(
                "institutional_memory_policy must be InstitutionalMemoryPolicy"
            )
        self._institutional_memory_mode = institutional
        self._institutional_memory_policy = institutional_memory_policy
        from agents.cognition.configuration import (
            CognitionInstitutionalDecayMode,
            CognitionInstitutionConceptMode,
        )
        from agents.cognition.institutional_decay import InstitutionDecayPolicy

        decay = (
            CognitionInstitutionalDecayMode.DISABLED
            if institutional_decay_mode is None
            else institutional_decay_mode
        )
        if type(decay) is not CognitionInstitutionalDecayMode:
            raise TypeError(
                "institutional_decay_mode must be CognitionInstitutionalDecayMode"
            )
        if decay is CognitionInstitutionalDecayMode.DISABLED:
            institutional_decay_policy = None
        elif institutional_decay_policy is None:
            from agents.cognition.institutional_decay import (
                default_institutional_decay_policy,
            )

            institutional_decay_policy = default_institutional_decay_policy()
        elif type(institutional_decay_policy) is not InstitutionDecayPolicy:
            raise TypeError("institutional_decay_policy must be InstitutionDecayPolicy")
        if (
            decay is CognitionInstitutionalDecayMode.DETERMINISTIC
            and self._institution_concept_mode
            is not CognitionInstitutionConceptMode.DETERMINISTIC
        ):
            raise ValueError("institutional_decay_requires_local_concepts")
        self._institutional_decay_mode = decay
        self._institutional_decay_policy = institutional_decay_policy
        self._prepared_institutional_decay: object | None = None
        from agents.cognition.configuration import CognitionCulturalNarrativeMode
        from agents.cognition.cultural_narratives import CulturalNarrativePolicy

        narrative_mode = (
            CognitionCulturalNarrativeMode.DISABLED
            if cultural_narrative_mode is None
            else cultural_narrative_mode
        )
        if type(narrative_mode) is not CognitionCulturalNarrativeMode:
            raise TypeError(
                "cultural_narrative_mode must be CognitionCulturalNarrativeMode"
            )
        if narrative_mode is CognitionCulturalNarrativeMode.DISABLED:
            narrative_policy = None
        elif cultural_narrative_policy is None:
            from agents.cognition.cultural_narratives import (
                default_cultural_narrative_policy,
            )

            narrative_policy = default_cultural_narrative_policy()
        elif not isinstance(cultural_narrative_policy, CulturalNarrativePolicy):
            raise TypeError(
                "cultural_narrative_policy must be CulturalNarrativePolicy "
                "or GenerationalNarrativePolicy"
            )
        else:
            narrative_policy = cultural_narrative_policy
        self._cultural_narrative_mode = narrative_mode
        self._cultural_narrative_policy = narrative_policy
        self._generational_narratives_spec = generational_narratives_spec
        from agents.cognition.budget import CognitiveBudgetPolicy
        from agents.cognition.configuration import CognitionBudgetMode

        budget_mode = (
            CognitionBudgetMode.DISABLED
            if cognitive_budget_mode is None
            else cognitive_budget_mode
        )
        if type(budget_mode) is not CognitionBudgetMode:
            raise TypeError("cognitive_budget_mode must be CognitionBudgetMode")
        if budget_mode is CognitionBudgetMode.DISABLED:
            budget_policy = None
        elif cognitive_budget_policy is None:
            from agents.cognition.budget import default_cognitive_budget_policy

            budget_policy = default_cognitive_budget_policy()
        elif type(cognitive_budget_policy) is not CognitiveBudgetPolicy:
            raise TypeError("cognitive_budget_policy must be CognitiveBudgetPolicy")
        else:
            budget_policy = cognitive_budget_policy
        self._cognitive_budget_mode = budget_mode
        self._cognitive_budget_policy = budget_policy
        self._tick_budget_ledger: object | None = None
        self._last_cognitive_budget_audit: object | None = None
        from agents.cognition.competence import CompetenceBeliefPolicy
        from agents.cognition.configuration import CognitionSkillLearningMode

        skill_mode = (
            CognitionSkillLearningMode.DISABLED
            if skill_learning_mode is None
            else skill_learning_mode
        )
        if type(skill_mode) is not CognitionSkillLearningMode:
            raise TypeError("skill_learning_mode must be CognitionSkillLearningMode")
        if skill_mode is CognitionSkillLearningMode.DISABLED:
            competence_belief_policy = None
        elif competence_belief_policy is None:
            from agents.cognition.competence import default_competence_belief_policy

            competence_belief_policy = default_competence_belief_policy()
        elif type(competence_belief_policy) is not CompetenceBeliefPolicy:
            raise TypeError("competence_belief_policy must be CompetenceBeliefPolicy")
        self._skill_learning_mode = skill_mode
        self._competence_policy = competence_belief_policy
        from agents.cognition.configuration import CognitionTeachingInteractionMode
        from agents.cognition.teaching import TeachingClaimPolicy

        teaching_mode = (
            CognitionTeachingInteractionMode.DISABLED
            if teaching_interaction_mode is None
            else teaching_interaction_mode
        )
        if type(teaching_mode) is not CognitionTeachingInteractionMode:
            raise TypeError(
                "teaching_interaction_mode must be CognitionTeachingInteractionMode"
            )
        if teaching_mode is CognitionTeachingInteractionMode.DISABLED:
            teaching_policy = None
        elif teaching_claim_policy is None:
            teaching_policy = TeachingClaimPolicy()
        elif type(teaching_claim_policy) is not TeachingClaimPolicy:
            raise TypeError("teaching_claim_policy must be TeachingClaimPolicy")
        else:
            teaching_policy = teaching_claim_policy
        self._teaching_mode = teaching_mode
        self._teaching_policy = teaching_policy
        if caregiving_cognition_mode is None:
            self._caregiving_cognition_mode = None
            self._care_action_policy = None
        elif type(caregiving_cognition_mode) is not str:
            raise TypeError("caregiving_cognition_mode must be str or None")
        elif caregiving_cognition_mode not in {"disabled", "deterministic"}:
            raise ValueError(
                f"unknown caregiving_cognition_mode {caregiving_cognition_mode!r}"
            )
        else:
            self._caregiving_cognition_mode = caregiving_cognition_mode
            self._care_action_policy = care_action_policy
            if caregiving_cognition_mode == "deterministic":
                _LOG.info(
                    "caregiving_cognition_bind mode=deterministic policy_version=%s",
                    "caregiving-bias.v1",
                )
        self._developmental_mid_run_admit = False
        self._developmental_entity_learning_rates: dict[str, float] = {}
        if developmental_stage_learning_rates is None:
            self._developmental_stage_learning_rates = {}
        elif isinstance(developmental_stage_learning_rates, dict):
            self._developmental_stage_learning_rates = {
                str(stage): float(rate)
                for stage, rate in developmental_stage_learning_rates.items()
            }
        else:
            raise TypeError("developmental_stage_learning_rates must be a dict or None")
        if developmental_learning_spec is None:
            self._developmental_learning_spec = None
            _LOG.info(
                "developmental_learning_bind developmental_learning_active=%s "
                "domain_count=%s source_count=%s",
                False,
                0,
                0,
            )
        else:
            # Duck-type bind: avoid cognition→simulation import.
            domains = getattr(developmental_learning_spec, "enabled_domains", None)
            sources = getattr(developmental_learning_spec, "enabled_sources", None)
            mode = getattr(
                developmental_learning_spec, "developmental_learning_mode", None
            )
            if (
                not isinstance(domains, tuple)
                or not isinstance(sources, tuple)
                or mode != "deterministic"
            ):
                raise TypeError(
                    "developmental_learning_spec must expose enabled_domains, "
                    "enabled_sources, and developmental_learning_mode=deterministic"
                )
            self._developmental_learning_spec = developmental_learning_spec
            _LOG.info(
                "developmental_learning_bind developmental_learning_active=%s "
                "domain_count=%s source_count=%s",
                True,
                len(domains),
                len(sources),
            )
        if mentorship_spec is None:
            self._mentorship_spec = None
            _LOG.info(
                "mentorship_bind mentorship_active=%s content_kind_count=%s",
                False,
                0,
            )
        else:
            kinds = getattr(mentorship_spec, "enabled_content_kinds", None)
            mode = getattr(mentorship_spec, "mentorship_mode", None)
            if not isinstance(kinds, tuple) or mode != "deterministic":
                raise TypeError(
                    "mentorship_spec must expose enabled_content_kinds and "
                    "mentorship_mode=deterministic"
                )
            self._mentorship_spec = mentorship_spec
            _LOG.info(
                "mentorship_bind mentorship_active=%s content_kind_count=%s",
                True,
                len(kinds),
            )
        if cultural_features_spec is None:
            self._cultural_features_spec = None
            _LOG.info(
                "cultural_features_bind cultural_features_active=%s "
                "feature_kind_count=%s",
                False,
                0,
            )
        else:
            kinds = getattr(cultural_features_spec, "enabled_feature_kinds", None)
            mode = getattr(cultural_features_spec, "cultural_feature_mode", None)
            if not isinstance(kinds, tuple) or mode != "deterministic":
                raise TypeError(
                    "cultural_features_spec must expose enabled_feature_kinds and "
                    "cultural_feature_mode=deterministic"
                )
            self._cultural_features_spec = cultural_features_spec
            _LOG.info(
                "cultural_features_bind cultural_features_active=%s "
                "feature_kind_count=%s",
                True,
                len(kinds),
            )
        if type(durable_records_active) is not bool:
            raise TypeError("durable_records_active must be bool")
        self._durable_records_active = durable_records_active
        _LOG.info(
            "durable_records_bind durable_records_active=%s",
            self._durable_records_active,
        )
        if type(knowledge_repositories_active) is not bool:
            raise TypeError("knowledge_repositories_active must be bool")
        self._knowledge_repositories_active = knowledge_repositories_active
        _LOG.info(
            "knowledge_repositories_bind knowledge_repositories_active=%s",
            self._knowledge_repositories_active,
        )
        if type(possession_succession_active) is not bool:
            raise TypeError("possession_succession_active must be bool")
        self._possession_succession_active = possession_succession_active
        if possession_succession_active:
            _LOG.info(
                "possession_succession_bind possession_succession_active=%s",
                True,
            )
        if type(structured_commitments_active) is not bool:
            raise TypeError("structured_commitments_active must be bool")
        self._structured_commitments_active = structured_commitments_active
        if max_open_interpretations is None:
            self._max_open_interpretations = None
        else:
            if type(max_open_interpretations) is not int or isinstance(
                max_open_interpretations, bool
            ):
                raise TypeError("max_open_interpretations must be int or None")
            self._max_open_interpretations = max_open_interpretations
        if type(commitment_horizon_ticks) is not int or isinstance(
            commitment_horizon_ticks, bool
        ):
            raise TypeError("commitment_horizon_ticks must be int")
        self._commitment_horizon_ticks = commitment_horizon_ticks
        if type(subjective_valuation_active) is not bool:
            raise TypeError("subjective_valuation_active must be bool")
        self._subjective_valuation_active = subjective_valuation_active
        if type(horizon_ticks) is not int or isinstance(horizon_ticks, bool):
            raise TypeError("horizon_ticks must be int")
        if type(max_bundle) is not int or isinstance(max_bundle, bool):
            raise TypeError("max_bundle must be int")
        self._subjective_valuation_horizon = horizon_ticks
        self._subjective_valuation_max_bundle = max_bundle
        if type(resource_exchange_profile_active) is not bool:
            raise TypeError("resource_exchange_profile_active must be bool")
        if type(acceptance_window_ticks) is not int or isinstance(
            acceptance_window_ticks, bool
        ):
            raise TypeError("acceptance_window_ticks must be int")
        self._resource_exchange_profile_active = resource_exchange_profile_active
        self._acceptance_window_ticks = acceptance_window_ticks
        if type(collective_projects_active) is not bool:
            raise TypeError("collective_projects_active must be bool")
        self._collective_projects_active = collective_projects_active
        if type(public_goods_active) is not bool:
            raise TypeError("public_goods_active must be bool")
        self._public_goods_active = public_goods_active
        _LOG.info(
            "resource_exchange_profile_active=%s acceptance_window_ticks=%s",
            resource_exchange_profile_active,
            acceptance_window_ticks,
        )
        if subjective_valuation_active:
            _LOG.debug(
                "subjective_valuation_bind subjective_valuation_active=%s "
                "horizon_ticks=%s max_bundle=%s",
                True,
                horizon_ticks,
                max_bundle,
            )
        if structured_commitments_active:
            _LOG.debug(
                "structured_commitments_bind structured_commitments_active=%s "
                "max_open_interpretations=%s",
                True,
                self._max_open_interpretations,
            )
        if knowledge_genealogy_spec is None:
            self._knowledge_genealogy_spec = None
            self._knowledge_genealogy_seed_material = None
            _LOG.debug(
                "knowledge_genealogy_bind knowledge_genealogy_active=%s",
                False,
            )
        else:
            kinds = getattr(knowledge_genealogy_spec, "enabled_kinds", None)
            mode = getattr(knowledge_genealogy_spec, "knowledge_genealogy_mode", None)
            lineage = getattr(knowledge_genealogy_spec, "lineage_policy", None)
            if (
                not isinstance(kinds, tuple)
                or mode != "deterministic"
                or lineage is None
            ):
                raise TypeError(
                    "knowledge_genealogy_spec must expose enabled_kinds, "
                    "knowledge_genealogy_mode=deterministic, and lineage_policy"
                )
            self._knowledge_genealogy_spec = knowledge_genealogy_spec
            self._knowledge_genealogy_seed_material = knowledge_genealogy_seed_material
            _LOG.info(
                "knowledge_genealogy_bind knowledge_genealogy_active=%s "
                "kind_count=%s max_entries=%s max_hop_depth=%s",
                True,
                len(kinds),
                getattr(lineage, "max_entries_per_owner", None),
                getattr(lineage, "max_hop_depth", None),
            )
        self._bind_bounded_experimentation(bounded_experimentation_spec)
        self.bind_measurement(measurement_enabled)
        from agents.cognition.production import ProductionKnowledgeMode

        production_mode = (
            ProductionKnowledgeMode.DISABLED
            if production_knowledge_mode is None
            else production_knowledge_mode
        )
        if type(production_mode) is not ProductionKnowledgeMode:
            raise TypeError("production_knowledge_mode must be ProductionKnowledgeMode")
        self._production_knowledge_mode = production_mode
        if type(supply_chains_active) is not bool:
            raise TypeError("supply_chains_active must be bool")
        self._supply_chains_active = supply_chains_active
        if regional_migration_cognition_mode is None:
            regional_mode = "disabled"
        elif regional_migration_cognition_mode not in {"disabled", "deterministic"}:
            raise ValueError("regional_migration_cognition_mode is invalid")
        else:
            regional_mode = regional_migration_cognition_mode
        if (
            type(regional_migration_hop_limit) is not int
            or regional_migration_hop_limit < 1
        ):
            raise ValueError("regional_migration_hop_limit must be positive")
        self._regional_migration_cognition_mode = regional_mode
        self._regional_migration_hop_limit = regional_migration_hop_limit
        if type(production_allow_provider) is not bool:
            raise TypeError("production_allow_provider must be bool")
        self._production_allow_provider = (
            production_allow_provider
            if production_mode is ProductionKnowledgeMode.DETERMINISTIC
            else False
        )
        self._deferred_dissonance: tuple[object, ...] = ()
        self._last_developmental_audits: tuple[object, ...] = ()
        self._last_mentorship_audits: tuple[object, ...] = ()
        self._last_cultural_feature_audits: tuple[object, ...] = ()
        self._last_practical_knowledge_audits: tuple[object, ...] = ()

    def export_fork_state(self) -> CognitiveLoopForkState:
        """Export mutable loop state that is not static configuration."""
        from agents.cognition.budget import TickBudgetLedger

        tick_budget_state = (
            self._tick_budget_ledger.export_fork_state()
            if type(self._tick_budget_ledger) is TickBudgetLedger
            else None
        )
        return CognitiveLoopForkState(
            counterfactual_state=self._counterfactual_state,
            last_counterfactual_scenarios=self._last_counterfactual_scenarios,
            deferred_dissonance=self._deferred_dissonance,
            last_developmental_audits=self._last_developmental_audits,
            last_mentorship_audits=self._last_mentorship_audits,
            last_cultural_feature_audits=self._last_cultural_feature_audits,
            last_practical_knowledge_audits=self._last_practical_knowledge_audits,
            last_cognitive_budget_audit=self._last_cognitive_budget_audit,
            tick_budget_ledger=tick_budget_state,
            prepared_institutional_decay=self._prepared_institutional_decay,
            prepared_organization_concepts=self._prepared_organization_concepts,
            prepared_organization_operations=self._prepared_organization_operations,
            prepared_market_institutions=self._prepared_market_institutions,
            prepared_emergent_prices=self._prepared_emergent_prices,
            prepared_credit_relationships=self._prepared_credit_relationships,
            prepared_accounting_ledger=self._prepared_accounting_ledger,
            prepared_organization_agency=self._prepared_organization_agency,
            prepared_formal_rules=self._prepared_formal_rules,
            prepared_disputes=self._prepared_disputes,
            prepared_evidence=self._prepared_evidence,
            prepared_representation=self._prepared_representation,
            prepared_diplomacy=self._prepared_diplomacy,
            prepared_organized_conflict=self._prepared_organized_conflict,
            prepared_borders=self._prepared_borders,
            prepared_migration_displacement=self._prepared_migration_displacement,
            prepared_migration_displacement_biases=tuple(
                sorted(self._prepared_migration_displacement_biases.items())
            ),
            symbolic_translation_applications=tuple(
                tuple(sorted(item.items()))
                for item in self._symbolic_translation_applications
            ),
            developmental_entity_learning_rates=tuple(
                sorted(self._developmental_entity_learning_rates.items())
            ),
            developmental_stage_learning_rates=tuple(
                sorted(self._developmental_stage_learning_rates.items())
            ),
            experiment_ledger=self._experiment_ledger,
        )

    def restore_fork_state(self, state: CognitiveLoopForkState) -> None:
        """Install captured mutable loop state into a fresh loop."""
        if type(state) is not CognitiveLoopForkState:
            raise CognitiveLoopForkStateError(
                "fork_state_unsupported", "invalid loop fork state"
            )
        self._counterfactual_state = state.counterfactual_state
        self._last_counterfactual_scenarios = tuple(state.last_counterfactual_scenarios)
        self._deferred_dissonance = tuple(state.deferred_dissonance)
        self._last_developmental_audits = tuple(state.last_developmental_audits)
        self._last_mentorship_audits = tuple(state.last_mentorship_audits)
        self._last_cultural_feature_audits = tuple(state.last_cultural_feature_audits)
        self._last_practical_knowledge_audits = tuple(
            state.last_practical_knowledge_audits
        )
        self._last_cognitive_budget_audit = state.last_cognitive_budget_audit
        if state.tick_budget_ledger is None:
            self._tick_budget_ledger = None
        else:
            from agents.cognition.budget import TickBudgetLedger

            policy = self._cognitive_budget_policy
            if policy is None:
                raise CognitiveLoopForkStateError(
                    "fork_state_unsupported", "budget ledger without policy"
                )
            self._tick_budget_ledger = TickBudgetLedger.from_fork_state(
                state.tick_budget_ledger, policy=policy
            )
        self._prepared_institutional_decay = state.prepared_institutional_decay
        self._prepared_organization_concepts = state.prepared_organization_concepts
        self._prepared_organization_operations = state.prepared_organization_operations
        self._prepared_market_institutions = state.prepared_market_institutions
        self._prepared_emergent_prices = state.prepared_emergent_prices
        self._prepared_credit_relationships = state.prepared_credit_relationships
        self._prepared_accounting_ledger = state.prepared_accounting_ledger
        self._prepared_organization_agency = state.prepared_organization_agency
        self._prepared_formal_rules = state.prepared_formal_rules
        self._prepared_disputes = state.prepared_disputes
        self._prepared_evidence = state.prepared_evidence
        self._prepared_representation = state.prepared_representation
        self._prepared_diplomacy = state.prepared_diplomacy
        self._prepared_organized_conflict = state.prepared_organized_conflict
        self._prepared_borders = state.prepared_borders
        self._prepared_migration_displacement = state.prepared_migration_displacement
        self._prepared_migration_displacement_biases = dict(
            state.prepared_migration_displacement_biases
        )
        self._symbolic_translation_applications = [
            dict(cast("Sequence[tuple[str, object]]", item))
            for item in state.symbolic_translation_applications
        ]
        self._developmental_entity_learning_rates = dict(
            state.developmental_entity_learning_rates
        )
        self._developmental_stage_learning_rates = dict(
            state.developmental_stage_learning_rates
        )
        self._experiment_ledger = cast(
            "ExperimentLedger | None", state.experiment_ledger
        )

    def _prepare_reputation(self, loop_input: CognitiveLoopInput) -> object | None:
        from agents.cognition.configuration import CognitionReputationMode
        from agents.cognition.reputation import (
            ReputationLedger,
            apply_reputation_update,
        )

        if self._reputation_mode is not CognitionReputationMode.DETERMINISTIC:
            return None
        snapshot = loop_input.snapshot
        if snapshot is None or snapshot.social_identity is None:
            return None
        from agents.cognition.communication import project_trust_inputs

        carried = snapshot.reputation
        ledger = carried if type(carried) is ReputationLedger else None
        trust_by_speaker: dict[str, float] = {}
        identity = snapshot.social_identity
        for communication in loop_input.observation.communications:
            speaker = _reputation_agent(identity, communication.speaker_id)
            if speaker is None or speaker.value in trust_by_speaker:
                continue
            profile = next(
                (
                    item
                    for item in snapshot.relationships
                    if getattr(item, "target_id", None) == speaker
                ),
                None,
            )
            if profile is None:
                continue
            trust, _confidence = project_trust_inputs(profile)
            trust_by_speaker[speaker.value] = trust
        for envelope in snapshot.inbox:
            speaker_id = envelope.sender_id
            if speaker_id.value in trust_by_speaker:
                continue
            profile = next(
                (
                    item
                    for item in snapshot.relationships
                    if getattr(item, "target_id", None) == speaker_id
                ),
                None,
            )
            if profile is None:
                continue
            trust, _confidence = project_trust_inputs(profile)
            trust_by_speaker[speaker_id.value] = trust
        return apply_reputation_update(
            owner_id=loop_input.agent_id,
            tick=loop_input.observation.tick,
            observation=loop_input.observation,
            social_identity=identity,
            ledger=ledger,
            policy=self._reputation_policy,
            memories=snapshot.memories,
            source_trust_by_speaker=trust_by_speaker,
            inbox=snapshot.inbox,
        )

    def _prepare_territorial_claims(
        self, loop_input: CognitiveLoopInput
    ) -> object | None:
        from agents.cognition.configuration import CognitionTerritorialClaimMode
        from agents.cognition.territorial import (
            TerritorialClaimLedger,
            apply_territorial_update,
            relationship_projection,
        )

        if (
            self._territorial_claim_mode
            is not CognitionTerritorialClaimMode.DETERMINISTIC
        ):
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.territorial_claims
        ledger = carried if type(carried) is TerritorialClaimLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        trust_by_speaker: dict[str, float] = {}
        if snapshot is not None and identity is not None:
            speakers: list[object] = []
            for communication in loop_input.observation.communications:
                resolved = _reputation_agent(identity, communication.speaker_id)
                if resolved is not None:
                    speakers.append(resolved)
            for envelope in snapshot.inbox:
                speakers.append(envelope.sender_id)
            for speaker in speakers:
                key = getattr(speaker, "value", None)
                if not isinstance(key, str) or key in trust_by_speaker:
                    continue
                profile = next(
                    (
                        item
                        for item in snapshot.relationships
                        if getattr(item, "target_id", None) == speaker
                    ),
                    None,
                )
                trust, _resentment, _fear = relationship_projection(profile)
                trust_by_speaker[key] = trust
        return apply_territorial_update(
            owner_id=loop_input.agent_id,
            tick=loop_input.observation.tick,
            observation=loop_input.observation,
            social_identity=identity,
            ledger=ledger,
            policy=cast("TerritorialClaimPolicy", self._territorial_claim_policy),
            memories=() if snapshot is None else snapshot.memories,
            source_trust_by_speaker=trust_by_speaker,
            inbox=() if snapshot is None else snapshot.inbox,
        )

    def _prepare_group_formation(self, loop_input: CognitiveLoopInput) -> object | None:
        """Refresh one owner's ledger. Disabled mode does not call the updater."""
        from agents.cognition.configuration import CognitionGroupFormationMode
        from agents.cognition.group_formation import GroupLedger, apply_group_update

        owner_id = loop_input.agent_id.value
        tick = loop_input.observation.tick
        _LOG.debug(
            "group_command_unchanged owner_id=%s tick=%s",
            owner_id,
            tick,
        )
        if self._group_formation_mode is not CognitionGroupFormationMode.DETERMINISTIC:
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.group_formation
        ledger = carried if type(carried) is GroupLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            return None
        from agents.cognition.communication import project_trust_inputs

        trust: dict[str, float] = {}
        for profile in snapshot.relationships:
            target = getattr(profile, "target_id", None)
            key = getattr(target, "value", None)
            if not isinstance(key, str) or key in trust:
                continue
            mapped, _confidence = project_trust_inputs(profile)
            trust[key] = mapped
        return apply_group_update(
            loop_input.observation,
            identity,
            trust,
            ledger,
            self._group_formation_policy,
        )

    def _prepare_social_norms(self, loop_input: CognitiveLoopInput) -> object | None:
        """Refresh one owner's norm ledger. Disabled mode leaves it absent."""
        from agents.cognition.configuration import CognitionSocialNormMode
        from agents.cognition.social_norms import NormLedger, apply_norm_update

        owner_id = loop_input.agent_id.value
        tick = loop_input.observation.tick
        if self._social_norm_mode is not CognitionSocialNormMode.DETERMINISTIC:
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.social_norms
        ledger = carried if type(carried) is NormLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "norm_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            return None
        updated = apply_norm_update(
            loop_input.observation,
            identity,
            ledger,
            self._social_norm_policy,
        )
        _LOG.debug(
            "social_norms_carried owner_id=%s belief_count=%s tick=%s",
            owner_id,
            0 if updated is None else len(updated.beliefs),
            tick,
        )
        return updated

    def _prepare_social_conventions(
        self, loop_input: CognitiveLoopInput
    ) -> object | None:
        """Refresh one owner's convention ledger. Disabled mode leaves it absent."""
        from agents.cognition.configuration import CognitionSocialConventionMode
        from agents.cognition.social_conventions import (
            ConventionLedger,
            apply_convention_update,
        )

        owner_id = loop_input.agent_id.value
        tick = loop_input.observation.tick
        if self._social_convention_mode is not (
            CognitionSocialConventionMode.DETERMINISTIC
        ):
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.social_conventions
        ledger = carried if type(carried) is ConventionLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "convention_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            return None
        memories = () if snapshot is None else snapshot.memories
        updated = apply_convention_update(
            loop_input.observation,
            identity,
            ledger,
            memories=memories,
            policy=self._social_convention_policy,
        )
        _LOG.debug(
            "social_conventions_carried owner_id=%s belief_count=%s tick=%s",
            owner_id,
            0 if updated is None else len(updated.beliefs),
            tick,
        )
        return updated

    def _social_convention_penalties(
        self,
        loop_input: CognitiveLoopInput,
        ledger: object | None,
        futures: object,
    ) -> dict[str, float] | None:
        """Habit bias once futures exist. Disabled callers pass ``None``."""
        from agents.cognition.configuration import CognitionSocialConventionMode
        from agents.cognition.social_conventions import convention_habit_penalties

        if (
            self._social_convention_mode
            is not CognitionSocialConventionMode.DETERMINISTIC
            or ledger is None
        ):
            return None
        penalties = convention_habit_penalties(
            ledger,
            loop_input.observation,
            getattr(futures, "futures", ()),
            mode=self._social_convention_mode,
            policy=self._social_convention_policy,
        )
        mapped = dict(penalties)
        _LOG.debug(
            "convention_penalty_applied future_count=%s",
            len(mapped),
        )
        return mapped

    def _prepare_artifact_interpretations(
        self, loop_input: CognitiveLoopInput
    ) -> object | None:
        """Refresh one owner's artifact readings. Disabled mode leaves it absent."""
        from agents.cognition.artifacts import (
            ArtifactInterpretationLedger,
            ArtifactInterpretationMode,
            apply_artifact_interpretation_update,
        )

        owner_id = loop_input.agent_id
        tick = loop_input.observation.tick
        if self._artifact_interpretation_mode is not (
            ArtifactInterpretationMode.DETERMINISTIC
        ):
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.artifact_interpretations
        ledger = carried if type(carried) is ArtifactInterpretationLedger else None
        updated = apply_artifact_interpretation_update(
            loop_input.observation,
            owner_id,
            ledger,
        )
        _LOG.debug(
            "artifact_interpretations_carried owner_id=%s entry_count=%s tick=%s",
            owner_id.value,
            0 if updated is None else len(updated.interpretations),
            tick,
        )
        return updated

    def _prepare_possession_legitimacy(
        self, loop_input: CognitiveLoopInput
    ) -> object | None:
        """Refresh one owner's legitimacy ledger from public possession facts."""
        from agents.cognition.possession_legitimacy import (
            PossessionAlignmentContext,
            PossessionLegitimacyLedger,
            apply_possession_legitimacy_update,
        )
        from world.observations import ObservedKinshipVisible

        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.possession_legitimacy
        previous = carried if type(carried) is PossessionLegitimacyLedger else None
        alignment = None
        body = loop_input.observation.self_body
        visible = None if body is None else body.kinship_visible
        if type(visible) is ObservedKinshipVisible:
            alignment = PossessionAlignmentContext(
                kinship_on=True,
                children_of={
                    loop_input.observation.observer_id.value: visible.children
                },
            )
        updated = apply_possession_legitimacy_update(
            loop_input.observation,
            previous,
            owner_id=loop_input.agent_id,
            alignment=alignment,
        )
        if (
            previous is None
            and not updated.supports
            and not updated.claims
            and not updated.sanctions
        ):
            return None
        return updated

    def _prepare_structured_commitments(
        self, loop_input: CognitiveLoopInput
    ) -> object | None:
        """Refresh one owner's commitment ledger from that owner's observations."""
        from agents.cognition.structured_commitments import (
            StructuredCommitmentLedger,
            apply_structured_commitment_update,
            empty_structured_commitments,
            forget_structured_commitments,
            link_structured_commitment_traces,
        )

        if not self._structured_commitments_active:
            snapshot = loop_input.snapshot
            carried = None if snapshot is None else snapshot.structured_commitments
            return carried
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.structured_commitments
        previous = (
            carried
            if type(carried) is StructuredCommitmentLedger
            else empty_structured_commitments(
                loop_input.agent_id,
                max_open_interpretations=self._max_open_interpretations or 8,
            )
        )
        updated = apply_structured_commitment_update(
            previous, loop_input.observation, tick=loop_input.observation.tick
        )
        memories = () if snapshot is None else tuple(snapshot.memories)
        updated = link_structured_commitment_traces(updated, memories)
        updated = forget_structured_commitments(updated, memories)
        if not updated.interpretations:
            return None
        return updated

    def _prepare_subjective_valuations(
        self,
        loop_input: CognitiveLoopInput,
        *,
        world_model: object | None,
        emotional_evaluation: object | None,
    ) -> tuple[
        SubjectiveValuationLedger | None,
        ScarcityBeliefLedger | None,
        AcceptanceMemoryLedger | None,
    ]:
        """Appraise this owner after observation and before deliberation."""
        from agents.cognition.configuration import CognitionWorldModelMode
        from agents.cognition.models import EmotionKind
        from agents.cognition.subjective_value import refresh_owner_ledgers
        from agents.models import GoalStatus
        from world.observations import ObservedItemPlacement
        from world.values import ItemKind

        if not self._subjective_valuation_active:
            return None, None, None
        observation = loop_input.observation
        snapshot = loop_input.snapshot
        held: dict[ItemKind, int] = {}
        ground: list[ItemKind] = []
        for item in observation.items:
            if item.placement is ObservedItemPlacement.HELD_BY_SELF:
                held[item.kind] = held.get(item.kind, 0) + 1
            elif item.placement in {
                ObservedItemPlacement.GROUND_HERE,
                ObservedItemPlacement.CORPSE_HERE,
            }:
                ground.append(item.kind)
        other_held: list[ItemKind] = []
        holdings = observation.exchange_visible_holdings
        if holdings is not None:
            other_held.extend(holding.kind for holding in holdings)
        plan_kinds: set[ItemKind] = set()
        goals = () if snapshot is None else snapshot.goals
        for goal in goals:
            if goal.status is not GoalStatus.ACTIVE:
                continue
            plan_kinds.update(_item_kinds_named(goal.description))
        recipes = None if snapshot is None else snapshot.recipe_beliefs
        beliefs = () if recipes is None else getattr(recipes, "beliefs", ())
        for belief in beliefs:
            recipe_id = getattr(belief, "recipe_id", None)
            if recipe_id is not None:
                plan_kinds.update(_item_kinds_named(recipe_id.value))
        risk_active = False
        intensities = getattr(emotional_evaluation, "intensities", ())
        for intensity in intensities:
            if intensity.kind is EmotionKind.FEAR and intensity.intensity > 0:
                risk_active = True
        future_kinds: frozenset[ItemKind] = frozenset()
        if self._world_model_mode is CognitionWorldModelMode.ENABLED:
            future_kinds = _resource_loss_kinds(world_model)
        body = observation.self_body
        judgment_kind, counterparty = _answered_proposal(observation)
        max_judgments = min(32, self._subjective_valuation_max_bundle * 4)
        acceptance = self._fold_acceptance_memory(
            observation, snapshot, owner_id=loop_input.agent_id
        )
        acceptance_counts = None
        if acceptance is not None:
            from agents.cognition.acceptance_memory import received_count_for

            acceptance_counts = {
                kind: received_count_for(acceptance, kind) for kind in ItemKind
            }
        valuations, scarcity = refresh_owner_ledgers(
            owner_id=loop_input.agent_id,
            valuations=None if snapshot is None else snapshot.subjective_valuations,
            scarcity=None if snapshot is None else snapshot.scarcity_beliefs,
            tick=observation.tick,
            hunger=0 if body is None else int(body.hunger.value),
            thirst=0 if body is None else int(body.thirst.value),
            health=100 if body is None else int(body.health.value),
            body_present=body is not None,
            held_counts=held,
            ground_kinds=tuple(ground),
            other_held_kinds=tuple(other_held),
            location_id=None if body is None else body.location_id,
            plan_kinds=frozenset(plan_kinds),
            risk_active=risk_active,
            future_kinds=future_kinds,
            acceptance_counts=acceptance_counts,
            judgment_kind=judgment_kind,
            counterparty_id=counterparty,
            max_judgments=max_judgments,
        )
        return valuations, scarcity, acceptance

    def _fold_acceptance_memory(
        self,
        observation: Observation,
        snapshot: object | None,
        *,
        owner_id: object,
    ) -> AcceptanceMemoryLedger | None:
        """Update this owner's acceptance rows from observed completions."""
        from agents.cognition.acceptance_memory import (
            AcceptanceMemoryLedger,
            empty_acceptance_memories,
            note_exchange_completed,
        )
        from world.values import ItemKind

        if not self._resource_exchange_profile_active:
            return None
        from agents.models import AgentId

        if type(owner_id) is not AgentId:
            return None
        carried = (
            None if snapshot is None else getattr(snapshot, "acceptance_memories", None)
        )
        if type(carried) is AcceptanceMemoryLedger and carried.owner_id == owner_id:
            ledger = carried
        else:
            ledger = empty_acceptance_memories(owner_id)
        by_value = {kind.value: kind for kind in ItemKind}
        for occurrence in getattr(observation, "occurrences", ()):
            facts = getattr(occurrence, "public_facts", {})
            if facts.get("kind") != "exchange_completed":
                continue
            provenance = getattr(occurrence, "provenance", None)
            source_tick = getattr(provenance, "source_tick", None)
            if type(source_tick) is not int:
                continue
            give_ids = tuple(str(item) for item in facts.get("give_item_ids", ()))
            take_ids = tuple(str(item) for item in facts.get("take_item_ids", ()))
            give_kinds = tuple(
                by_value[token]
                for token in facts.get("give_item_kinds", ())
                if token in by_value
            )
            take_kinds = tuple(
                by_value[token]
                for token in facts.get("take_item_kinds", ())
                if token in by_value
            )
            actor = getattr(occurrence, "actor_id", None)
            other = getattr(occurrence, "other_entity_id", None)
            actor_id = getattr(actor, "value", actor)
            other_id = getattr(other, "value", other)
            if type(actor_id) is not str or type(other_id) is not str:
                continue
            ledger, status = note_exchange_completed(
                ledger,
                observation_tick=observation.tick,
                source_tick=source_tick,
                window_ticks=self._acceptance_window_ticks,
                actor_id=actor_id,
                counterparty_id=other_id,
                give_item_ids=give_ids,
                take_item_ids=take_ids,
                give_item_kinds=give_kinds,
                take_item_kinds=take_kinds,
            )
            _LOG.debug(
                "acceptance_folded owner_id=%s source_tick=%s status=%s "
                "give_kinds=%s take_kinds=%s",
                ledger.owner_id.value,
                source_tick,
                status,
                ",".join(kind.value for kind in give_kinds),
                ",".join(kind.value for kind in take_kinds),
            )
        return ledger

    def _prepare_semantic_naming(
        self,
        loop_input: CognitiveLoopInput,
        *,
        group_formation: object | None = None,
        social_norms: object | None = None,
        social_conventions: object | None = None,
    ) -> object | None:
        """Refresh one owner's terminology ledger. Disabled mode leaves it absent."""
        from agents.cognition.configuration import CognitionSemanticNamingMode
        from agents.cognition.semantic_naming import (
            TerminologyLedger,
            apply_naming_update,
        )

        owner_id = loop_input.agent_id.value
        if self._semantic_naming_mode is not CognitionSemanticNamingMode.DETERMINISTIC:
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.semantic_naming
        ledger = carried if type(carried) is TerminologyLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "naming_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            return None
        cues = _build_naming_cue_summary(
            group_formation=group_formation,
            social_norms=social_norms,
            social_conventions=social_conventions,
        )
        memories = () if snapshot is None else snapshot.memories
        updated = apply_naming_update(
            loop_input.observation,
            identity,
            ledger,
            memories=memories,
            cues=cues,
            policy=self._semantic_naming_policy,
        )
        _LOG.debug(
            "semantic_naming_carried owner_id=%s binding_count=%s",
            owner_id,
            0 if updated is None else len(updated.bindings),
        )
        return updated

    def _build_symbolic_cue_summary(
        self, observation: object
    ) -> SymbolicCueSummary | None:
        """Closed cue bag of opaque observed entity keys only."""
        from agents.cognition.symbolic_language import SymbolicCueSummary

        keys: list[str] = []
        self_body = getattr(observation, "self_body", None)
        location = getattr(self_body, "location_id", None)
        if location is not None:
            keys.append(str(location.value))
        for body in getattr(observation, "visible_bodies", ()) or ():
            entity = getattr(body, "entity_id", None)
            if entity is not None:
                keys.append(str(entity.value))
        return SymbolicCueSummary(observed_entity_keys=tuple(keys))

    def _prepare_symbolic_language(
        self,
        loop_input: CognitiveLoopInput,
        *,
        semantic_naming: object | None,
    ) -> object | None:
        """Refresh one owner's composition ledger from active terminology."""
        from agents.cognition.configuration import CognitionSymbolicLanguageMode
        from agents.cognition.semantic_naming import TerminologyLedger
        from agents.cognition.symbolic_language import (
            SymbolicLedger,
            apply_symbolic_update,
        )

        owner_id = loop_input.agent_id.value
        if (
            self._symbolic_language_mode
            is not CognitionSymbolicLanguageMode.DETERMINISTIC
        ):
            return None
        if type(semantic_naming) is not TerminologyLedger:
            _LOG.warning(
                "symbolic_carry_rejected reason=%s",
                "constituent_missing",
            )
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.symbolic_language
        ledger = carried if type(carried) is SymbolicLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "symbolic_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            return None
        cues = self._build_symbolic_cue_summary(loop_input.observation)
        memories = () if snapshot is None else snapshot.memories
        self._symbolic_translation_applications = []
        updated = apply_symbolic_update(
            loop_input.observation,
            identity,
            ledger,
            semantic_naming,
            memories=memories,
            cues=cues,
            policy=self._symbolic_language_policy,
            translation=None if snapshot is None else snapshot.translation,
            translation_applications=self._symbolic_translation_applications,
        )
        _LOG.debug(
            "symbolic_language_carried owner_id=%s composition_count=%s",
            owner_id,
            0 if updated is None else len(updated.compositions),
        )
        return updated

    def _prepare_translation(
        self,
        loop_input: CognitiveLoopInput,
        *,
        semantic_naming: object | None,
        symbolic_language: object | None,
        advice_delta: Sequence[object] = (),
        mentorship: object | None = None,
    ) -> object | None:
        """Refresh one owner's foreign-term hypotheses after naming/symbolic."""
        from agents.cognition.configuration import CognitionTranslationMode
        from agents.cognition.semantic_naming import TerminologyLedger
        from agents.cognition.translation import (
            TranslationLedger,
            apply_translation_update,
        )

        owner_id = loop_input.agent_id.value
        if self._translation_mode is not CognitionTranslationMode.DETERMINISTIC:
            return None
        if type(semantic_naming) is not TerminologyLedger:
            _LOG.warning(
                "translation_carry_rejected reason=%s",
                "constituent_missing",
            )
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.translation
        ledger = carried if type(carried) is TranslationLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "translation_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            return None
        updated = apply_translation_update(
            loop_input.observation,
            identity,
            ledger,
            semantic_naming,
            symbolic_language,
            memories=snapshot.memories,
            advice_delta=advice_delta,
            mentorship=mentorship,
            policy=self._translation_policy,
        )
        if updated is not None and self._symbolic_translation_applications:
            from agents.cognition.translation import (
                TranslationApplicationKind,
                TranslationApplicationOutcome,
                record_translation_application,
            )

            for row in self._symbolic_translation_applications:
                try:
                    updated = record_translation_application(
                        updated,
                        semantic_naming,
                        mapping_id=str(row.get("mapping_id")),
                        kind=TranslationApplicationKind.SYMBOLIC_INTERPRETATION,
                        outcome=TranslationApplicationOutcome(str(row.get("outcome"))),
                        tick=loop_input.observation.tick,
                        message_id=row.get("message_id"),  # type: ignore[arg-type]
                        target_binding_id=row.get("target_binding_id"),  # type: ignore[arg-type]
                    )
                except (TypeError, ValueError):
                    _LOG.warning(
                        "translation_application_rejected reason=%s",
                        "invalid_application",
                    )
            self._symbolic_translation_applications = []
        _LOG.debug(
            "translation_carried owner_id=%s mapping_count=%s",
            owner_id,
            0 if updated is None else len(updated.mappings),
        )
        return updated

    def _prepare_institution_concepts(
        self,
        loop_input: CognitiveLoopInput,
        *,
        social_norms: object | None,
        social_conventions: object | None,
        group_formation: object | None,
        possession_legitimacy: object | None,
        advice_delta: Sequence[object] = (),
        mentorship: object | None = None,
        commons_candidates: object | None = None,
    ) -> object | None:
        """Refresh one owner's subjective institution concepts after ledgers."""
        from agents.cognition.configuration import (
            CognitionInstitutionalDecayMode,
            CognitionInstitutionConceptMode,
        )
        from agents.cognition.institution_concepts import (
            InstitutionConceptLedger,
            apply_institution_concept_update,
        )

        owner_id = loop_input.agent_id.value
        if (
            self._institution_concept_mode
            is not CognitionInstitutionConceptMode.DETERMINISTIC
        ):
            self._prepared_institutional_decay = None
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.institution_concepts
        ledger = carried if type(carried) is InstitutionConceptLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "institution_concept_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            self._prepared_institutional_decay = None
            return None
        updated: object | None
        if (
            self._institutional_decay_mode
            is CognitionInstitutionalDecayMode.DETERMINISTIC
        ):
            from agents.cognition.institutional_decay import (
                apply_institution_decay_update,
            )

            paired = apply_institution_decay_update(
                observation=loop_input.observation,
                identity=identity,
                previous_concepts=ledger,
                previous_decay=getattr(snapshot, "institutional_decay", None),
                norms=social_norms,
                conventions=social_conventions,
                groups=group_formation,
                possession=possession_legitimacy,
                memories=snapshot.memories,
                advice_delta=advice_delta,
                mentorship=mentorship,
                prior_offices=getattr(snapshot, "office_concepts", None),
                prior_institutional_memory=getattr(
                    snapshot, "institutional_memory", None
                ),
                commons_candidates=commons_candidates,
                policy=self._institutional_decay_policy,
            )
            self._prepared_institutional_decay = paired.decay
            updated = paired.concepts
        else:
            self._prepared_institutional_decay = None
            updated = apply_institution_concept_update(
                loop_input.observation,
                identity,
                ledger,
                norms=social_norms,
                conventions=social_conventions,
                groups=group_formation,
                possession=possession_legitimacy,
                memories=snapshot.memories,
                advice_delta=advice_delta,
                mentorship=mentorship,
                commons_candidates=commons_candidates,
                policy=self._institution_concept_policy,
            )
        _LOG.debug(
            "institution_concepts_carried owner_id=%s concept_count=%s",
            owner_id,
            0 if updated is None else len(updated.concepts),
        )
        return updated

    def _prepare_organization_concepts(
        self,
        loop_input: CognitiveLoopInput,
        *,
        institution_concepts: object | None,
        offices: object | None,
        group_formation: object | None,
        collective_decisions: object | None,
        structured_commitments: object | None,
        social_conventions: object | None,
    ) -> object | None:
        """Refresh one owner's organization beliefs from prepared owner inputs."""
        from agents.cognition.configuration import CognitionOrganizationMode
        from agents.cognition.organization_concepts import (
            OrganizationConceptLedger,
            OrganizationConceptPolicy,
            apply_organization_concept_update,
        )

        owner_id = loop_input.agent_id.value
        if (
            self._organization_concept_mode
            is not CognitionOrganizationMode.DETERMINISTIC
        ):
            self._prepared_organization_concepts = None
            return None
        snapshot = loop_input.snapshot
        carried = (
            None
            if snapshot is None
            else getattr(snapshot, "organization_concepts", None)
        )
        ledger = carried if type(carried) is OrganizationConceptLedger else None
        policy = self._organization_concept_policy
        if type(policy) is not OrganizationConceptPolicy:
            raise TypeError(
                "organization_concept_policy must be OrganizationConceptPolicy"
            )
        updated = apply_organization_concept_update(
            owner_id=owner_id,
            tick=loop_input.observation.tick,
            observation=loop_input.observation,
            prior=ledger,
            institution_concepts=institution_concepts,
            offices=offices,
            group_formation=group_formation,
            collective_decisions=collective_decisions,
            structured_commitments=structured_commitments,
            social_conventions=social_conventions,
            policy=policy,
        )
        self._prepared_organization_concepts = updated
        _LOG.debug(
            "organization_concepts_carried owner_id=%s concept_count=%s",
            owner_id,
            len(updated.concepts),
        )
        return updated

    def _prepare_organization_operations(
        self,
        loop_input: CognitiveLoopInput,
        organization_concepts: object | None,
        offices: object | None,
        collective_decisions: object | None,
        structured_commitments: object | None,
        possession_legitimacy: object | None,
    ) -> object | None:
        """Refresh one owner's operational sidecar after concept preparation."""
        from agents.cognition.configuration import CognitionOrganizationMode
        from agents.cognition.organization_operations import (
            OrganizationOperationLedger,
            OrganizationOperationPolicy,
            apply_organization_operation_update,
        )

        if (
            self._organization_concept_mode
            is not CognitionOrganizationMode.DETERMINISTIC
        ):
            self._prepared_organization_operations = None
            return None
        snapshot = loop_input.snapshot
        carried = (
            None
            if snapshot is None
            else getattr(snapshot, "organization_operations", None)
        )
        ledger = carried if type(carried) is OrganizationOperationLedger else None
        policy = self._organization_operation_policy
        if type(policy) is not OrganizationOperationPolicy:
            raise TypeError(
                "organization_operation_policy must be OrganizationOperationPolicy"
            )
        updated = apply_organization_operation_update(
            owner_id=loop_input.agent_id,
            tick=loop_input.observation.tick,
            observation=loop_input.observation,
            prior=ledger,
            organization_concepts=organization_concepts,
            offices=offices,
            collective_decisions=collective_decisions,
            structured_commitments=structured_commitments,
            possession_legitimacy=possession_legitimacy,
            policy=policy,
        )
        self._prepared_organization_operations = updated
        _LOG.debug(
            "organization_operations_carried owner_id=%s concepts=%s decisions=%s "
            "actions=%s",
            loop_input.agent_id.value,
            len(updated.concepts),
            sum(len(item.decisions) for item in updated.concepts),
            sum(len(item.actions) for item in updated.concepts),
        )
        return updated

    def _prepare_market_institutions(
        self,
        loop_input: CognitiveLoopInput,
        organization_concepts: object | None,
        offices: object | None,
    ) -> object | None:
        """Refresh one owner's market institution ledger from own evidence."""
        from agents.cognition.configuration import CognitionMarketMode
        from agents.cognition.market_institutions import (
            MarketInstitutionLedger,
            MarketInstitutionPolicy,
            apply_market_institution_update,
        )

        if self._market_institution_mode is not CognitionMarketMode.DETERMINISTIC:
            self._prepared_market_institutions = None
            return None
        snapshot = loop_input.snapshot
        carried = (
            None if snapshot is None else getattr(snapshot, "market_institutions", None)
        )
        ledger = carried if type(carried) is MarketInstitutionLedger else None
        policy = self._market_institution_policy
        if type(policy) is not MarketInstitutionPolicy:
            raise TypeError("market_institution_policy must be MarketInstitutionPolicy")
        updated = apply_market_institution_update(
            owner_id=loop_input.agent_id,
            tick=loop_input.observation.tick,
            observation=loop_input.observation,
            prior=ledger,
            offices=offices,
            organization_concepts=organization_concepts,
            policy=policy,
        )
        self._prepared_market_institutions = updated
        _LOG.debug(
            "market_institutions_carried venues=%s observations=%s notices=%s",
            len(updated.venues),
            sum(len(venue.observations) for venue in updated.venues),
            len(updated.notices),
        )
        return updated

    def _prepare_emergent_prices(
        self,
        loop_input: CognitiveLoopInput,
        subjective_valuations: object | None,
        acceptance_memories: object | None,
    ) -> object | None:
        """Refresh one owner's price expectations from own evidence only."""
        from dataclasses import dataclass, field

        from agents.cognition.acceptance_memory import AcceptanceMemoryLedger
        from agents.cognition.configuration import CognitionPriceMode
        from agents.cognition.emergent_prices import (
            EmergentPriceLedger,
            EmergentPricePolicy,
            PriceQuote,
            PriceQuoteSource,
            apply_emergent_price_update,
            canonical_exchange_pair,
            make_price_observation,
            price_venue_token,
            quote_direction_for,
        )
        from agents.cognition.subjective_value import SubjectiveValuationLedger
        from world.identifiers import EntityId
        from world.values import ItemKind

        @dataclass
        class _PriceAggregate:
            exchange: int = 0
            proposed: int = 0
            withdrawn: int = 0
            item: int = 0
            unit: int = 0
            parties: set[str] = field(default_factory=set)

        if self._price_expectation_mode is not CognitionPriceMode.DETERMINISTIC:
            self._prepared_emergent_prices = None
            return None
        snapshot = loop_input.snapshot
        carried = (
            None if snapshot is None else getattr(snapshot, "emergent_prices", None)
        )
        ledger = carried if type(carried) is EmergentPriceLedger else None
        policy = self._price_expectation_policy
        if type(policy) is not EmergentPricePolicy:
            raise TypeError("price_expectation_policy must be EmergentPricePolicy")
        observation = loop_input.observation
        tick = observation.tick
        observer = getattr(observation, "observer_id", None)
        observer_value = getattr(observer, "value", None)
        owner_value = (
            observer_value if type(observer_value) is str else loop_input.agent_id.value
        )
        body = getattr(observation, "self_body", None)
        location = getattr(body, "location_id", None)
        venue = (
            price_venue_token(location.value)
            if isinstance(location, EntityId)
            else "none"
        )
        kinds = {kind.value: kind for kind in ItemKind}
        aggregates: dict[tuple[int, ItemKind, ItemKind], _PriceAggregate] = {}
        quotes: list[object] = []
        for occurrence in getattr(observation, "occurrences", ()):
            facts = getattr(occurrence, "public_facts", None) or {}
            kind = facts.get("kind")
            if kind not in {
                "exchange_completed",
                "exchange_proposed",
                "exchange_withdrawn",
            }:
                continue
            provenance = getattr(occurrence, "provenance", None)
            source_tick = getattr(provenance, "source_tick", None)
            if (
                isinstance(source_tick, bool)
                or type(source_tick) is not int
                or source_tick < 0
                or source_tick > tick
            ):
                continue
            give_kinds = tuple(
                kinds[value]
                for value in facts.get("give_item_kinds", ())
                if value in kinds
            )
            take_kinds = tuple(
                kinds[value]
                for value in facts.get("take_item_kinds", ())
                if value in kinds
            )
            pair = canonical_exchange_pair(give_kinds, take_kinds)
            if pair is None:
                continue
            item_kind, unit_kind = pair
            item_count = give_kinds.count(item_kind) + take_kinds.count(item_kind)
            unit_count = give_kinds.count(unit_kind) + take_kinds.count(unit_kind)
            if item_count <= 0 or unit_count <= 0:
                continue
            ratio = unit_count * 1_000 // item_count
            if ratio > policy.ratio_max_milli:
                continue
            other = getattr(occurrence, "other_entity_id", None)
            counterparty = other if type(other) is EntityId else None
            if kind == "exchange_completed":
                key = (source_tick, item_kind, unit_kind)
                aggregate = aggregates.setdefault(key, _PriceAggregate())
                aggregate.exchange += 1
                aggregate.item += item_count
                aggregate.unit += unit_count
                if counterparty is not None:
                    aggregate.parties.add(counterparty.value)
            elif counterparty is not None:
                quotes.append(
                    PriceQuote(
                        item_kind=item_kind,
                        unit_kind=unit_kind,
                        venue_id=venue,
                        direction=quote_direction_for(
                            item_kind=item_kind,
                            unit_kind=unit_kind,
                            give_kinds=give_kinds,
                        ),
                        counterparty_id=counterparty,
                        ratio_milli=ratio,
                        confidence_milli=500,
                        source=PriceQuoteSource.OBSERVED_OFFER,
                        source_tick=source_tick,
                        first_tick=tick,
                        last_tick=tick,
                    )
                )
        observations = tuple(
            make_price_observation(
                source_tick=source_tick,
                item_kind=item_kind,
                unit_kind=unit_kind,
                counterparty_ids=tuple(
                    EntityId(value) for value in sorted(aggregate.parties)
                ),
                exchange_count=aggregate.exchange,
                proposed_count=aggregate.proposed,
                withdrawn_count=aggregate.withdrawn,
                observed_ratio_milli=(
                    aggregate.unit * 1_000 // aggregate.item
                    if aggregate.item > 0
                    else None
                ),
            )
            for (source_tick, item_kind, unit_kind), aggregate in sorted(
                aggregates.items(),
                key=lambda item: (
                    item[0][0],
                    item[0][1].value,
                    item[0][2].value,
                ),
            )
        )
        valuation_ledger = (
            subjective_valuations
            if type(subjective_valuations) is SubjectiveValuationLedger
            else None
        )
        acceptance_ledger = (
            acceptance_memories
            if type(acceptance_memories) is AcceptanceMemoryLedger
            else None
        )
        quotes.extend(
            cast(
                "list[PriceQuote]",
                self._received_price_quotes(
                    observation,
                    owner_value=owner_value,
                    venue=venue,
                    tick=tick,
                ),
            )
        )
        updated = apply_emergent_price_update(
            owner_id=loop_input.agent_id,
            tick=tick,
            observations=observations,
            observed_quotes=tuple(cast("list[PriceQuote]", quotes)),
            prior=ledger,
            valuations=valuation_ledger,
            acceptance=acceptance_ledger,
            policy=policy,
        )
        self._prepared_emergent_prices = updated
        _LOG.debug(
            "emergent_prices_carried rows=%s observations=%s notices=%s",
            len(updated.rows),
            len(observations),
            len(updated.notices),
        )
        return updated

    def _prepare_credit_relationships(
        self,
        loop_input: CognitiveLoopInput,
        structured_commitments: object | None,
        emergent_prices: object | None,
    ) -> object | None:
        """Refresh one owner's credit beliefs from owner-scoped evidence only."""
        from agents.cognition.communication import project_trust_inputs
        from agents.cognition.configuration import CognitionCreditMode
        from agents.cognition.credit_relationships import (
            CreditCounterpartySignal,
            CreditRelationshipLedger,
            CreditRelationshipPolicy,
            apply_credit_relationship_update,
        )
        from agents.cognition.emergent_prices import EmergentPriceLedger
        from agents.cognition.structured_commitments import (
            StructuredCommitmentLedger,
        )
        from world.identifiers import EntityId

        if self._credit_relationship_mode is not CognitionCreditMode.DETERMINISTIC:
            self._prepared_credit_relationships = None
            return None
        snapshot = loop_input.snapshot
        carried = (
            None
            if snapshot is None
            else getattr(snapshot, "credit_relationships", None)
        )
        prior = carried if type(carried) is CreditRelationshipLedger else None
        policy = self._credit_relationship_policy
        if type(policy) is not CreditRelationshipPolicy:
            raise TypeError(
                "credit_relationship_policy must be CreditRelationshipPolicy"
            )
        observation = loop_input.observation
        tick = observation.tick
        observer = getattr(observation, "observer_id", None)
        observer_value = getattr(observer, "value", None)
        owner_value = (
            observer_value if type(observer_value) is str else loop_input.agent_id.value
        )
        commitments = (
            structured_commitments
            if type(structured_commitments) is StructuredCommitmentLedger
            else None
        )
        prices = (
            emergent_prices if type(emergent_prices) is EmergentPriceLedger else None
        )
        signals: list[CreditCounterpartySignal] = []
        relationships = () if snapshot is None else tuple(snapshot.relationships)
        for profile in relationships:
            source = getattr(profile, "source_id", None)
            target = getattr(profile, "target_id", None)
            source_value = getattr(source, "value", None)
            target_value = getattr(target, "value", None)
            if source_value == owner_value and type(target_value) is str:
                other = target_value
            elif target_value == owner_value and type(source_value) is str:
                other = source_value
            else:
                continue
            trust, confidence = project_trust_inputs(profile)
            signals.append(
                CreditCounterpartySignal(
                    counterparty_id=EntityId(other),
                    trust_milli=max(0, min(1_000, round(trust * 1_000))),
                    confidence_milli=max(0, min(1_000, round(confidence * 1_000))),
                )
            )
        claims = self._received_credit_claims(observation, owner_value)
        repayments = self._credit_repayment_observations(
            observation, owner_value, prior
        )
        updated = apply_credit_relationship_update(
            owner_id=loop_input.agent_id,
            tick=tick,
            claims=cast("Any", claims),
            repayments=cast("Any", repayments),
            prior=prior,
            commitments=commitments,
            prices=prices,
            signals=tuple(signals),
            policy=policy,
        )
        self._prepared_credit_relationships = updated
        _LOG.debug(
            "credit_relationships_carried rows=%s claims=%s notices=%s",
            len(updated.rows),
            sum(len(row.claims) for row in updated.rows),
            len(updated.notices),
        )
        return updated

    def _received_credit_claims(
        self, observation: object, owner_value: str
    ) -> tuple[object, ...]:
        """Parse received ``crd_v1`` frames into owner-scoped claims."""
        from agents.cognition.credit_relationships import (
            CreditAct,
            CreditClaim,
            CreditClaimSource,
            CreditCollateralKind,
            CreditCondition,
            CreditDirection,
            CreditTerms,
        )
        from world.credit_relationships import parse_credit_claim_relation
        from world.identifiers import EntityId
        from world.values import ItemKind

        claims: list[CreditClaim] = []
        dropped = 0
        tick_value = getattr(observation, "tick", None)
        tick = tick_value if type(tick_value) is int else 0
        for communication in getattr(observation, "communications", ()):
            speaker = getattr(communication, "speaker_id", None)
            listener = getattr(communication, "listener_id", None)
            speaker_value = getattr(speaker, "value", None)
            listener_value = getattr(listener, "value", None)
            if speaker_value != owner_value and listener_value != owner_value:
                continue
            if speaker_value == owner_value and listener_value == owner_value:
                continue
            counterparty_value = (
                speaker_value if speaker_value != owner_value else listener_value
            )
            if type(counterparty_value) is not str:
                continue
            utterance = getattr(communication, "utterance", None)
            content = getattr(utterance, "content", None)
            for relation in getattr(content, "relations", ()):
                try:
                    frame = parse_credit_claim_relation(relation)
                except (TypeError, ValueError):
                    dropped += 1
                    continue
                if frame is None:
                    continue
                try:
                    principal_kind = ItemKind(frame.principal_kind_token)
                    repayment_kind = ItemKind(frame.repayment_kind_token)
                except ValueError:
                    dropped += 1
                    continue
                collateral_item_kind = None
                if frame.collateral_item_token is not None:
                    try:
                        collateral_item_kind = ItemKind(frame.collateral_item_token)
                    except ValueError:
                        dropped += 1
                        continue
                try:
                    terms = CreditTerms(
                        principal_kind=principal_kind,
                        principal_quantity=frame.principal_quantity,
                        repayment_kind=repayment_kind,
                        repayment_quantity=frame.repayment_quantity,
                        due_tick=frame.due_tick,
                        condition=CreditCondition(frame.condition),
                        collateral_kind=CreditCollateralKind(frame.collateral_kind),
                        collateral_item_kind=collateral_item_kind,
                        collateral_quantity=frame.collateral_quantity,
                    )
                except ValueError:
                    dropped += 1
                    continue
                source = (
                    CreditClaimSource.SELF_AUTHORED
                    if speaker_value == owner_value
                    else CreditClaimSource.COMMUNICATED
                )
                claims.append(
                    CreditClaim(
                        act=CreditAct(frame.act.value),
                        direction=CreditDirection(frame.direction.value),
                        anchor=frame.anchor,
                        terms=terms,
                        paid_quantity=frame.paid_quantity,
                        opened_tick=frame.opened_tick,
                        confidence_milli=frame.confidence_milli,
                        counterparty_id=EntityId(counterparty_value),
                        source=source,
                        source_tick=tick,
                    )
                )
        if dropped:
            _LOG.warning("credit_frame_dropped count=%s", dropped)
        return tuple(claims)

    def _credit_repayment_observations(
        self,
        observation: object,
        owner_value: str,
        prior: object | None,
    ) -> tuple[object, ...]:
        """Collect owner-observed physical gives to credit counterparties."""
        from agents.cognition.credit_relationships import (
            CreditRelationshipLedger,
            CreditRepaymentObservation,
        )
        from world.identifiers import EntityId
        from world.values import ItemKind

        if type(prior) is not CreditRelationshipLedger:
            return ()
        counterparties = {row.counterparty_id.value for row in prior.rows}
        if not counterparties:
            return ()
        repayments: list[CreditRepaymentObservation] = []
        tick_value = getattr(observation, "tick", None)
        tick = tick_value if type(tick_value) is int else 0
        for occurrence in getattr(observation, "occurrences", ()):
            facts = getattr(occurrence, "public_facts", None) or {}
            if facts.get("kind") != "give":
                continue
            if facts.get("actor_id") != owner_value:
                continue
            target = facts.get("target_id")
            if target not in counterparties:
                continue
            try:
                item_kind = ItemKind(str(facts.get("item_kind")))
            except ValueError:
                continue
            provenance = getattr(occurrence, "provenance", None)
            source_tick = getattr(provenance, "source_tick", None)
            if (
                isinstance(source_tick, bool)
                or type(source_tick) is not int
                or source_tick < 0
            ):
                source_tick = tick
            repayments.append(
                CreditRepaymentObservation(
                    counterparty_id=EntityId(target),
                    item_kind=item_kind,
                    quantity=1,
                    tick=source_tick,
                )
            )
        return tuple(repayments)

    def _received_price_quotes(
        self,
        observation: object,
        *,
        owner_value: str,
        venue: str,
        tick: int,
    ) -> list[object]:
        """Fold received ``prc_v1`` frames into bounded communicated quotes."""
        from agents.cognition.emergent_prices import (
            PriceQuote,
            PriceQuoteSource,
        )
        from agents.cognition.emergent_prices_communication import (
            parse_price_claim_relation,
        )
        from world.identifiers import EntityId
        from world.values import ItemKind

        kinds = {kind.value: kind for kind in ItemKind}
        quotes: list[object] = []
        for communication in getattr(observation, "communications", ()):
            listener = getattr(communication, "listener_id", None)
            speaker = getattr(communication, "speaker_id", None)
            speaker_value = getattr(speaker, "value", None)
            listener_value = getattr(listener, "value", None)
            if listener_value != owner_value and speaker_value != owner_value:
                continue
            utterance = getattr(communication, "utterance", None)
            content = getattr(utterance, "content", None)
            for relation in getattr(content, "relations", ()):
                try:
                    claim = parse_price_claim_relation(relation)
                except (TypeError, ValueError):
                    _LOG.warning("price_frame_dropped reason_code=malformed")
                    continue
                if claim is None:
                    continue
                item_kind = kinds.get(claim.item_kind_token)
                unit_kind = kinds.get(claim.unit_token)
                if item_kind is None or unit_kind is None or item_kind is unit_kind:
                    _LOG.warning("price_frame_dropped reason_code=unresolved_unit")
                    continue
                if speaker_value == owner_value:
                    source = PriceQuoteSource.SELF_AUTHORED
                else:
                    source = PriceQuoteSource.COMMUNICATED
                quotes.append(
                    PriceQuote(
                        item_kind=item_kind,
                        unit_kind=unit_kind,
                        venue_id=venue,
                        direction=claim.direction,
                        counterparty_id=(
                            EntityId(speaker_value)
                            if type(speaker_value) is str
                            and speaker_value != owner_value
                            else None
                        ),
                        ratio_milli=claim.ratio_milli,
                        confidence_milli=claim.confidence_milli,
                        source=source,
                        source_tick=tick,
                        first_tick=tick,
                        last_tick=tick,
                    )
                )
        return quotes

    def _prepare_formal_rules(
        self,
        loop_input: CognitiveLoopInput,
        *,
        commons_candidates: object | None = None,
    ) -> object | None:
        """Refresh one owner's formal-rule ledger from owner-visible evidence."""
        from agents.cognition.configuration import CognitionFormalRuleMode
        from agents.cognition.formal_rules import (
            FormalRuleLedger,
            FormalRulePolicy,
            apply_formal_rule_update,
            generate_formal_rule_position,
        )

        if self._formal_rule_mode is not CognitionFormalRuleMode.DETERMINISTIC:
            self._prepared_formal_rules = None
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else getattr(snapshot, "formal_rules", None)
        prior = carried if type(carried) is FormalRuleLedger else None
        policy = self._formal_rule_policy
        if type(policy) is not FormalRulePolicy:
            raise TypeError("formal_rule_policy must be FormalRulePolicy")

        def prepared(name: str) -> object | None:
            return None if snapshot is None else getattr(snapshot, name, None)

        updated = apply_formal_rule_update(
            loop_input.agent_id,
            loop_input.observation.tick,
            loop_input.observation,
            prior,
            social_norms=prepared("social_norms"),
            social_conventions=prepared("social_conventions"),
            institution_concepts=prepared("institution_concepts"),
            office_concepts=prepared("office_concepts"),
            organization_concepts=prepared("organization_concepts"),
            collective_decisions=prepared("collective_decisions"),
            artifact_interpretations=prepared("artifact_interpretations"),
            commons_candidates=commons_candidates,
            policy=policy,
        )
        for rule in updated.rules:
            updated = generate_formal_rule_position(
                updated,
                tick=loop_input.observation.tick,
                rule_id=rule.rule_id,
                policy=policy,
            )
        self._prepared_formal_rules = updated
        _LOG.debug(
            "formal_rule_prepare mode=%s rules=%s",
            self._formal_rule_mode.value,
            len(updated.rules),
        )
        return updated

    def _prepare_disputes(
        self, loop_input: CognitiveLoopInput, memory: object | None
    ) -> object | None:
        """Refresh one owner's dispute ledger from owner-visible evidence."""
        from agents.cognition.configuration import CognitionDisputeMode
        from agents.cognition.legal_disputes import (
            DisputeLedger,
            DisputePolicy,
            apply_dispute_update,
            derive_authority_references,
            derive_rule_references,
            expire_dispute_resolutions,
            link_mediation_references,
        )

        if self._dispute_mode is not CognitionDisputeMode.DETERMINISTIC:
            self._prepared_disputes = None
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else getattr(snapshot, "disputes", None)
        prior = carried if type(carried) is DisputeLedger else None
        policy = self._dispute_policy
        if type(policy) is not DisputePolicy:
            raise TypeError("dispute_policy must be DisputePolicy")

        def prepared(name: str) -> object | None:
            return None if snapshot is None else getattr(snapshot, name, None)

        tick = loop_input.observation.tick
        updated = apply_dispute_update(
            loop_input.agent_id,
            tick,
            loop_input.observation,
            prior,
            identity=prepared("social_identity"),
            retrieved_memory_context=memory,
            structured_commitments=prepared("structured_commitments"),
            subjective_valuations=prepared("subjective_valuations"),
            mediation=prepared("mediation"),
            formal_rules=prepared("formal_rules"),
            offices=prepared("office_concepts"),
            institution_concepts=prepared("institution_concepts"),
            organization_concepts=prepared("organization_concepts"),
            collective_decisions=prepared("collective_decisions"),
            policy=policy,
        )
        updated = derive_rule_references(
            updated,
            formal_rules=prepared("formal_rules"),
            owner_id=loop_input.agent_id,
            policy=policy,
        )
        updated = link_mediation_references(
            updated,
            mediation=prepared("mediation"),
            owner_id=loop_input.agent_id,
            tick=tick,
            policy=policy,
        )
        updated = derive_authority_references(
            updated,
            owner_id=loop_input.agent_id,
            offices=prepared("office_concepts"),
            institution_concepts=prepared("institution_concepts"),
            organization_concepts=prepared("organization_concepts"),
            collective_decisions=prepared("collective_decisions"),
            mediation=prepared("mediation"),
            tick=tick,
            policy=policy,
        )
        updated = expire_dispute_resolutions(updated, tick, policy)
        self._prepared_disputes = updated
        _LOG.debug(
            "dispute_prepare mode=%s cases=%s claims=%s",
            self._dispute_mode.value,
            len(updated.cases),
            len(updated.claims),
        )
        return updated

    def _prepare_accounting_ledgers(
        self,
        loop_input: CognitiveLoopInput,
        *,
        structured_commitments: object | None,
        subjective_valuations: object | None,
        organizations: object | None,
    ) -> object | None:
        """Refresh one owner's accounting beliefs from owner-visible sources."""
        from agents.cognition.accounting_ledgers import (
            AccountingLedger,
            AccountingLedgerPolicy,
            AccountingRecordIntegrity,
            AccountingRecordObservation,
            accounting_record_token,
            apply_accounting_ledger_update,
        )
        from agents.cognition.configuration import CognitionAccountingLedgerMode

        if (
            self._accounting_ledger_mode
            is not CognitionAccountingLedgerMode.DETERMINISTIC
        ):
            self._prepared_accounting_ledger = None
            return None
        policy = self._accounting_ledger_policy
        if type(policy) is not AccountingLedgerPolicy:
            raise TypeError("accounting_ledger_policy must be AccountingLedgerPolicy")
        snapshot = loop_input.snapshot
        carried = (
            None if snapshot is None else getattr(snapshot, "accounting_ledger", None)
        )
        prior = carried if type(carried) is AccountingLedger else None
        observation = loop_input.observation
        tick = observation.tick
        integrity_by_value = {
            "intact": AccountingRecordIntegrity.INTACT,
            "damaged": AccountingRecordIntegrity.DAMAGED,
            "partially_lost": AccountingRecordIntegrity.PARTIALLY_LOST,
            "destroyed": AccountingRecordIntegrity.UNKNOWN,
        }
        records: list[AccountingRecordObservation] = []
        for ordinal, artifact in enumerate(observation.artifacts):
            genre = getattr(artifact, "record_genre", None)
            genre_value = getattr(genre, "value", None)
            integrity = getattr(artifact, "integrity", None)
            relations = tuple(
                (
                    relation.subject,
                    relation.predicate,
                    relation.object,
                )
                for relation in getattr(artifact.content, "relations", ())
            )
            records.append(
                AccountingRecordObservation(
                    record_token=accounting_record_token(artifact.entity_id.value),
                    record_genre=genre_value,
                    integrity=integrity_by_value.get(
                        getattr(integrity, "value", ""),
                        AccountingRecordIntegrity.UNKNOWN,
                    ),
                    content_revision=getattr(artifact, "content_revision", 0),
                    relations=relations,
                    tick=tick,
                    ordinal=ordinal,
                )
            )
        contributions: list[object] = []
        for project in getattr(observation, "collective_projects", ()):
            contributions.extend(getattr(project, "contributions", ()))
        commitments = (
            getattr(structured_commitments, "interpretations", None)
            if structured_commitments is not None
            else None
        )
        valuation_rows: tuple[object, ...] | None = None
        if subjective_valuations is not None:
            valuation_rows = (
                *getattr(subjective_valuations, "kind_rows", ()),
                *getattr(subjective_valuations, "judgment_rows", ()),
            )
        organization_rows = (
            getattr(organizations, "concepts", None)
            if organizations is not None
            else None
        )
        observer = getattr(observation, "observer_id", None)
        observer_value = getattr(observer, "value", None)
        owner_value = (
            observer_value if type(observer_value) is str else loop_input.agent_id.value
        )
        claims = self._received_accounting_claims(observation, owner_value)
        updated = apply_accounting_ledger_update(
            owner_id=loop_input.agent_id,
            tick=tick,
            records=tuple(records),
            claims=cast("Any", claims),
            prior=prior,
            commitments=(
                tuple(cast("list[object]", commitments))
                if commitments is not None
                else None
            ),
            valuations=(
                tuple(cast("list[object]", valuation_rows))
                if valuation_rows is not None
                else None
            ),
            contributions=tuple(contributions),
            organizations=(
                tuple(cast("list[object]", organization_rows))
                if organization_rows is not None
                else None
            ),
            policy=policy,
        )
        self._prepared_accounting_ledger = updated
        _LOG.debug(
            "accounting_ledger_carried entries=%s notices=%s",
            len(updated.entries),
            len(updated.notices),
        )
        return updated

    def _received_accounting_claims(
        self, observation: object, owner_value: str
    ) -> tuple[object, ...]:
        """Parse received ``acc_v1`` frames into owner-scoped claims."""
        from agents.cognition.accounting_ledgers import (
            AccountingAct,
            AccountingClaim,
            AccountingClaimSource,
            AccountingDirection,
            AccountingEntryKind,
            AccountingRecordAssessment,
            AccountingRecordIntegrity,
            AccountingTerms,
        )
        from world.accounting_ledgers import (
            AccountingFrameAct,
            AccountingFrameAssessment,
            AccountingFrameDirection,
            AccountingFrameEntryKind,
            AccountingFrameIntegrity,
            parse_accounting_entry_relation,
        )

        acts = {
            frame.value: member
            for frame, member in (
                (AccountingFrameAct.DECLARE_ENTRY, AccountingAct.DECLARE_ENTRY),
                (AccountingFrameAct.CITE_RECORD, AccountingAct.CITE_RECORD),
                (AccountingFrameAct.AFFIRM_ENTRY, AccountingAct.AFFIRM_ENTRY),
                (AccountingFrameAct.DISPUTE_ENTRY, AccountingAct.DISPUTE_ENTRY),
                (AccountingFrameAct.CORRECT_ENTRY, AccountingAct.CORRECT_ENTRY),
                (AccountingFrameAct.RETRACT_ENTRY, AccountingAct.RETRACT_ENTRY),
            )
        }
        kinds = {
            frame.value: member
            for frame, member in (
                (AccountingFrameEntryKind.EXCHANGE, AccountingEntryKind.EXCHANGE),
                (AccountingFrameEntryKind.DEBT, AccountingEntryKind.DEBT),
                (AccountingFrameEntryKind.INVENTORY, AccountingEntryKind.INVENTORY),
                (
                    AccountingFrameEntryKind.ORGANIZATIONAL_RESOURCE,
                    AccountingEntryKind.ORGANIZATIONAL_RESOURCE,
                ),
                (
                    AccountingFrameEntryKind.CONTRIBUTION,
                    AccountingEntryKind.CONTRIBUTION,
                ),
            )
        }
        directions = {
            frame.value: member
            for frame, member in (
                (AccountingFrameDirection.INFLOW, AccountingDirection.INFLOW),
                (AccountingFrameDirection.OUTFLOW, AccountingDirection.OUTFLOW),
                (AccountingFrameDirection.HOLDING, AccountingDirection.HOLDING),
                (
                    AccountingFrameDirection.RECEIVABLE,
                    AccountingDirection.RECEIVABLE,
                ),
                (AccountingFrameDirection.PAYABLE, AccountingDirection.PAYABLE),
                (
                    AccountingFrameDirection.CONTRIBUTION,
                    AccountingDirection.CONTRIBUTION,
                ),
            )
        }
        assessments = {
            frame.value: member
            for frame, member in (
                (
                    AccountingFrameAssessment.UNASSESSED,
                    AccountingRecordAssessment.UNASSESSED,
                ),
                (
                    AccountingFrameAssessment.CONSISTENT,
                    AccountingRecordAssessment.CONSISTENT,
                ),
                (
                    AccountingFrameAssessment.CONTRADICTED,
                    AccountingRecordAssessment.CONTRADICTED,
                ),
                (
                    AccountingFrameAssessment.OUTDATED,
                    AccountingRecordAssessment.OUTDATED,
                ),
                (
                    AccountingFrameAssessment.SUSPECTED_FRAUDULENT,
                    AccountingRecordAssessment.SUSPECTED_FRAUDULENT,
                ),
                (
                    AccountingFrameAssessment.DAMAGED,
                    AccountingRecordAssessment.DAMAGED,
                ),
            )
        }
        integrity_values = {
            frame.value: member
            for frame, member in (
                (AccountingFrameIntegrity.INTACT, AccountingRecordIntegrity.INTACT),
                (AccountingFrameIntegrity.DAMAGED, AccountingRecordIntegrity.DAMAGED),
                (
                    AccountingFrameIntegrity.PARTIALLY_LOST,
                    AccountingRecordIntegrity.PARTIALLY_LOST,
                ),
                (AccountingFrameIntegrity.UNKNOWN, AccountingRecordIntegrity.UNKNOWN),
            )
        }
        claims: list[AccountingClaim] = []
        tick_value = getattr(observation, "tick", None)
        tick = tick_value if type(tick_value) is int else 0
        for communication in getattr(observation, "communications", ()):
            speaker = getattr(communication, "speaker_id", None)
            listener = getattr(communication, "listener_id", None)
            speaker_value = getattr(speaker, "value", None)
            listener_value = getattr(listener, "value", None)
            if speaker_value != owner_value and listener_value != owner_value:
                continue
            if speaker_value == owner_value and listener_value == owner_value:
                continue
            counterparty_value = (
                speaker_value if speaker_value != owner_value else listener_value
            )
            if type(counterparty_value) is not str:
                continue
            utterance = getattr(communication, "utterance", None)
            content = getattr(utterance, "content", None)
            for relation in getattr(content, "relations", ()):
                frame = parse_accounting_entry_relation(relation)
                if frame is None:
                    continue
                act = acts.get(frame.act.value)
                kind = kinds.get(frame.entry_kind.value)
                direction = directions.get(frame.direction.value)
                assessment = assessments.get(frame.assessment.value)
                integrity = integrity_values.get(frame.integrity.value)
                if (
                    act is None
                    or kind is None
                    or direction is None
                    or assessment is None
                    or integrity is None
                ):
                    continue
                try:
                    claims.append(
                        AccountingClaim(
                            anchor=frame.entry_anchor,
                            terms=AccountingTerms(
                                entry_kind=kind,
                                direction=direction,
                                item_kind=frame.item_kind,
                                quantity=frame.quantity,
                            ),
                            act=act,
                            source=AccountingClaimSource.COMMUNICATED,
                            confidence_milli=frame.confidence_milli,
                            tick=min(tick, frame.tick),
                            ordinal=len(claims),
                            record_token=frame.record_token,
                            organization_token=frame.organization_token,
                            counterparty_token=frame.counterparty_token,
                            assessment=assessment,
                            integrity=integrity,
                        )
                    )
                except (ValueError, TypeError):
                    continue
        return tuple(claims)

    def _prepare_evidence(
        self,
        loop_input: CognitiveLoopInput,
        memory: object | None,
        accounting_candidates: tuple[object, ...] = (),
        measurement_candidates: tuple[object, ...] = (),
    ) -> object | None:
        """Refresh one owner's evidence ledger from owner-visible inputs.

        Only the owner's own observation, recall, commitments, reputation,
        relationships, offices, institutions, and rules are read. No world
        state, event store, command, or peer ledger enters this method.
        """
        from agents.cognition.configuration import CognitionEvidenceMode
        from agents.cognition.evidence_testimony import (
            EvidenceIntegrityBelief,
            EvidenceLedger,
            EvidenceObservedReference,
            EvidenceOwnerContext,
            EvidencePriorAgreement,
            EvidenceReferenceKind,
            EvidenceRememberedReference,
            apply_evidence_update,
            detect_evidence_contradictions,
            empty_evidence_ledger,
            evaluate_evidence,
        )

        if self._evidence_mode is not CognitionEvidenceMode.DETERMINISTIC:
            self._prepared_evidence = None
            return None
        snapshot = loop_input.snapshot
        tick = loop_input.observation.tick
        carried = None if snapshot is None else getattr(snapshot, "evidence", None)
        prior = (
            carried
            if type(carried) is EvidenceLedger
            else empty_evidence_ledger(loop_input.agent_id, tick=tick)
        )
        observation = loop_input.observation
        integrity_by_value = {
            "intact": EvidenceIntegrityBelief.INTACT,
            "damaged": EvidenceIntegrityBelief.DAMAGED,
            "partially_lost": EvidenceIntegrityBelief.PARTIALLY_LOST,
            "destroyed": EvidenceIntegrityBelief.DESTROYED_BELIEF,
        }
        observed: list[EvidenceObservedReference] = []
        for artifact in observation.artifacts:
            integrity = getattr(artifact, "integrity", None)
            observed.append(
                EvidenceObservedReference(
                    reference_kind=EvidenceReferenceKind.ARTIFACT,
                    reference_id=artifact.entity_id.value,
                    tick=tick,
                    integrity=integrity_by_value.get(
                        getattr(integrity, "value", ""),
                        EvidenceIntegrityBelief.UNCERTAIN,
                    ),
                    actor_id=artifact.author_id.value,
                    custodian_token=(
                        None
                        if artifact.custodian_repository_id is None
                        else artifact.custodian_repository_id.value
                    ),
                    owner_id=loop_input.agent_id.value,
                )
            )
        accounting_observed: list[EvidenceObservedReference] = []
        accounting_prior_agreements: list[EvidencePriorAgreement] = []
        for candidate in accounting_candidates:
            if type(candidate) is EvidenceObservedReference:
                accounting_observed.append(candidate)
            elif type(candidate) is EvidencePriorAgreement:
                accounting_prior_agreements.append(candidate)
        observed.extend(accounting_observed)
        measured_observed: list[EvidenceObservedReference] = []
        for candidate in measurement_candidates:
            if type(candidate) is EvidenceObservedReference:
                measured_observed.append(candidate)
        observed.extend(measured_observed)
        _LOG.debug(
            "measurement_evidence_candidates observed=%s",
            len(measured_observed),
        )
        _LOG.debug(
            "[FIX] accounting_evidence_candidates observed=%s prior=%s",
            len(accounting_observed),
            len(accounting_prior_agreements),
        )
        for repository in observation.repositories:
            observed.append(
                EvidenceObservedReference(
                    reference_kind=EvidenceReferenceKind.REPOSITORY_ENTRY,
                    reference_id=repository.repository_id.value,
                    tick=tick,
                    location_token=repository.location_id.value,
                    owner_id=loop_input.agent_id.value,
                )
            )
        for index, occurrence in enumerate(observation.occurrences):
            correlation = getattr(occurrence.provenance, "source_event_id", None)
            observed.append(
                EvidenceObservedReference(
                    reference_kind=EvidenceReferenceKind.OBSERVED_OCCURRENCE,
                    reference_id=f"{occurrence.kind}-{index}",
                    tick=tick,
                    correlation_id=(None if correlation is None else correlation.value),
                    actor_id=(
                        None
                        if occurrence.actor_id is None
                        else occurrence.actor_id.value
                    ),
                    owner_id=loop_input.agent_id.value,
                )
            )
        frames: list[Any] = []
        from agents.cognition.evidence_testimony_communication import (
            parse_evidence_frame_relation,
        )

        for communication in observation.communications:
            observed.append(
                EvidenceObservedReference(
                    reference_kind=EvidenceReferenceKind.OBSERVED_COMMUNICATION,
                    reference_id=communication.utterance.declared.communication_id.value,
                    tick=tick,
                    correlation_id=(
                        None
                        if communication.provenance.source_event_id is None
                        else communication.provenance.source_event_id.value
                    ),
                    actor_id=communication.speaker_id.value,
                    owner_id=loop_input.agent_id.value,
                )
            )
            for relation in communication.utterance.content.relations:
                frame = parse_evidence_frame_relation(relation)
                if frame is not None and getattr(frame, "witness_id", None) in (
                    None,
                    communication.speaker_id.value,
                ):
                    frames.append(frame)
        remembered: list[EvidenceRememberedReference] = []
        if memory is not None:
            for reconstruction in getattr(memory, "reconstructions", ()):
                owner_id = getattr(reconstruction, "owner_id", None)
                if owner_id is not None and owner_id != loop_input.agent_id:
                    continue
                anchor = (
                    reconstruction.source_memory_ids[0].value
                    if reconstruction.source_memory_ids
                    else reconstruction.reconstruction_id.value
                )
                remembered.append(
                    EvidenceRememberedReference(
                        memory_id=anchor,
                        tick=tick,
                        confidence=reconstruction.confidence,
                        reconstruction_id=reconstruction.reconstruction_id.value,
                        owner_id=loop_input.agent_id.value,
                    )
                )
        relationship_trust: list[tuple[str, float]] = []
        for profile in () if snapshot is None else snapshot.relationships:
            if profile.source_id != loop_input.agent_id:
                continue
            for dimension in profile.dimensions:
                if dimension.dimension.value != "trust":
                    continue
                relationship_trust.append(
                    (profile.target_id.value, (dimension.value + 1.0) / 2.0)
                )
        reputation_bands: list[tuple[str, str]] = []
        reputation_ledger = None if snapshot is None else snapshot.reputation
        for profile in getattr(reputation_ledger, "profiles", ()):
            reliability = profile.reliability.value
            if reliability >= 0.5:
                band = "trusted"
            elif reliability >= 0.2:
                band = "reliable"
            elif reliability <= -0.5:
                band = "distrusted"
            elif reliability <= -0.2:
                band = "unreliable"
            else:
                band = "neutral"
            reputation_bands.append((profile.target_id.value, band))
        context = EvidenceOwnerContext(
            relationship_trust=tuple(sorted(relationship_trust)),
            reputation_bands=tuple(sorted(reputation_bands)),
            governing_rule_ids=tuple(
                row.rule_id
                for row in getattr(
                    None if snapshot is None else snapshot.formal_rules, "rules", ()
                )
            ),
            office_refs=tuple(
                row.office_id
                for row in getattr(
                    None if snapshot is None else snapshot.office_concepts,
                    "offices",
                    (),
                )
            ),
            institution_refs=tuple(
                row.concept_id
                for row in getattr(
                    None if snapshot is None else snapshot.institution_concepts,
                    "concepts",
                    (),
                )
            ),
        )
        updated = apply_evidence_update(
            prior,
            owner_id=loop_input.agent_id,
            tick=tick,
            frames=tuple(frames),
            observed=tuple(observed),
            remembered=tuple(remembered),
            prior_agreements=tuple(accounting_prior_agreements),
        )
        updated = detect_evidence_contradictions(
            updated, owner_id=loop_input.agent_id, tick=tick
        )
        updated = evaluate_evidence(
            updated,
            owner_id=loop_input.agent_id,
            tick=tick,
            context=context,
        )
        self._prepared_evidence = updated
        _LOG.debug(
            "evidence_prepare mode=%s sources=%s testimony=%s items=%s "
            "contradictions=%s",
            self._evidence_mode.value,
            len(updated.sources),
            len(updated.testimony),
            len(updated.items),
            len(updated.contradictions),
        )
        return updated

    def _prepare_representation(
        self,
        loop_input: CognitiveLoopInput,
        *,
        organization_concepts: object | None,
        offices: object | None,
        collective_decisions: object | None,
        formal_rules: object | None,
    ) -> object | None:
        """Refresh one owner's representation beliefs from owner-visible inputs."""

        from agents.cognition.configuration import CognitionRepresentationMode
        from agents.cognition.delegation_representation import (
            RepresentationLedger,
            RepresentationPolicy,
            apply_representation_update,
            empty_representation_ledger,
        )

        if self._representation_mode is not CognitionRepresentationMode.DETERMINISTIC:
            self._prepared_representation = None
            return None
        snapshot = loop_input.snapshot
        tick = loop_input.observation.tick
        carried = (
            None if snapshot is None else getattr(snapshot, "representation", None)
        )
        prior = (
            carried
            if type(carried) is RepresentationLedger
            else empty_representation_ledger(loop_input.agent_id, tick=tick)
        )
        policy = self._representation_policy
        if type(policy) is not RepresentationPolicy:
            raise TypeError("representation_policy must be RepresentationPolicy")
        updated = apply_representation_update(
            owner_id=loop_input.agent_id,
            tick=tick,
            observation=loop_input.observation,
            prior=prior,
            organization_concepts=organization_concepts,
            offices=offices,
            collective_decisions=collective_decisions,
            formal_rules=formal_rules,
            policy=policy,
        )
        self._prepared_representation = updated
        _LOG.debug(
            "representation_prepare mode=%s mandates=%s positions=%s",
            self._representation_mode.value,
            len(updated.mandates),
            len(updated.positions),
        )
        return updated

    def _prepare_diplomacy(
        self,
        loop_input: CognitiveLoopInput,
        *,
        representation: object | None,
        organization_concepts: object | None,
        collective_decisions: object | None,
        structured_commitments: object | None,
        disputes: object | None,
        evidence: object | None,
    ) -> object | None:
        """Refresh one owner's diplomacy beliefs from owner-visible inputs."""

        from agents.cognition.configuration import CognitionDiplomacyMode
        from agents.cognition.diplomacy import (
            DiplomacyLedger,
            DiplomacyPolicy,
            apply_diplomacy_update,
            empty_diplomacy_ledger,
        )

        if self._diplomacy_mode is not CognitionDiplomacyMode.DETERMINISTIC:
            self._prepared_diplomacy = None
            return None
        snapshot = loop_input.snapshot
        tick = loop_input.observation.tick
        carried = None if snapshot is None else getattr(snapshot, "diplomacy", None)
        prior = (
            carried
            if type(carried) is DiplomacyLedger
            else empty_diplomacy_ledger(loop_input.agent_id, tick=tick)
        )
        policy = self._diplomacy_policy
        if type(policy) is not DiplomacyPolicy:
            raise TypeError("diplomacy_policy must be DiplomacyPolicy")
        updated = apply_diplomacy_update(
            owner_id=loop_input.agent_id,
            tick=tick,
            observation=loop_input.observation,
            prior=prior,
            representation=representation,
            organization_concepts=organization_concepts,
            collective_decisions=collective_decisions,
            structured_commitments=structured_commitments,
            disputes=disputes,
            evidence=evidence,
            policy=policy,
        )
        self._prepared_diplomacy = updated
        _LOG.debug(
            "diplomacy_prepare mode=%s relations=%s instruments=%s",
            self._diplomacy_mode.value,
            len(updated.relations),
            len(updated.instruments),
        )
        return updated

    def _prepare_organized_conflict(
        self,
        loop_input: CognitiveLoopInput,
        *,
        representation: object | None,
        diplomacy: object | None,
    ) -> object | None:
        """Refresh one owner's organized-conflict beliefs from visible inputs."""

        from agents.cognition.configuration import CognitionOrganizedConflictMode
        from agents.cognition.organized_conflict import (
            ConflictLedger,
            OrganizedConflictPolicy,
            apply_organized_conflict_update,
            empty_organized_conflict_ledger,
        )

        if (
            self._organized_conflict_mode
            is not CognitionOrganizedConflictMode.DETERMINISTIC
        ):
            self._prepared_organized_conflict = None
            return None
        snapshot = loop_input.snapshot
        tick = loop_input.observation.tick
        carried = (
            None if snapshot is None else getattr(snapshot, "organized_conflict", None)
        )
        prior = (
            carried
            if type(carried) is ConflictLedger
            else empty_organized_conflict_ledger(loop_input.agent_id, tick=tick)
        )
        policy = self._organized_conflict_policy
        if type(policy) is not OrganizedConflictPolicy:
            raise TypeError("organized_conflict_policy must be OrganizedConflictPolicy")
        updated = apply_organized_conflict_update(
            owner_id=loop_input.agent_id,
            tick=tick,
            observation=loop_input.observation,
            prior=prior,
            representation=representation,
            diplomacy=diplomacy,
            identity=None if snapshot is None else snapshot.social_identity,
            relationships=() if snapshot is None else snapshot.relationships,
            policy=policy,
        )
        self._prepared_organized_conflict = updated
        _LOG.debug(
            "organized_conflict_prepare mode=%s plans=%s observations=%s",
            self._organized_conflict_mode.value,
            len(updated.plans),
            len(updated.observations),
        )
        return updated

    def _prepare_borders(
        self,
        loop_input: CognitiveLoopInput,
        *,
        territorial_claims: object | None,
        organization_concepts: object | None,
        diplomacy: object | None,
    ) -> object | None:
        """Refresh one owner's border beliefs from visible local inputs."""
        from agents.cognition.borders import (
            BorderLedger,
            BordersPolicy,
            apply_borders_update,
            empty_border_ledger,
        )
        from agents.cognition.configuration import CognitionBordersMode

        if self._borders_mode is not CognitionBordersMode.DETERMINISTIC:
            self._prepared_borders = None
            return None
        policy = self._borders_policy
        if type(policy) is not BordersPolicy:
            raise TypeError("borders_policy must be BordersPolicy")
        snapshot = loop_input.snapshot
        tick = loop_input.observation.tick
        carried = None if snapshot is None else getattr(snapshot, "borders", None)
        prior = (
            carried
            if type(carried) is BorderLedger
            else empty_border_ledger(loop_input.agent_id)
        )
        updated = apply_borders_update(
            owner_id=loop_input.agent_id,
            tick=tick,
            observation=loop_input.observation,
            territorial_claims=territorial_claims,
            prior=prior,
            identity=None if snapshot is None else snapshot.social_identity,
            organization_concepts=organization_concepts,
            diplomacy=diplomacy,
            policy=policy,
            inbox=None if snapshot is None else snapshot.inbox,
        )
        self._prepared_borders = updated
        _LOG.debug(
            "borders_prepare mode=%s domains=%s agreements=%s",
            self._borders_mode.value,
            len(updated.domains),
            len(updated.agreements),
        )
        return updated

    def _prepare_migration_displacement(
        self,
        loop_input: CognitiveLoopInput,
        *,
        organization_concepts: object | None,
        institution_concepts: object | None,
        formal_rules: object | None,
        disputes: object | None,
        evidence: object | None,
        diplomacy: object | None,
        organized_conflict: object | None,
        borders: object | None,
    ) -> object | None:
        """Refresh one owner's migration beliefs and the next-step route bias."""
        from agents.cognition.configuration import CognitionMigrationDisplacementMode
        from agents.cognition.migration_displacement import (
            MigrationDisplacementLedger,
            MigrationDisplacementPolicy,
            apply_migration_displacement_update,
            empty_migration_displacement_ledger,
            migration_displacement_action_biases,
        )

        if (
            self._migration_displacement_mode
            is not CognitionMigrationDisplacementMode.DETERMINISTIC
        ):
            self._prepared_migration_displacement = None
            self._prepared_migration_displacement_biases = {}
            return None
        policy = self._migration_displacement_policy
        if type(policy) is not MigrationDisplacementPolicy:
            raise TypeError("migration_displacement_policy must be policy")
        snapshot = loop_input.snapshot
        observation = loop_input.observation
        carried = (
            None
            if snapshot is None
            else getattr(snapshot, "migration_displacement", None)
        )
        prior = (
            carried
            if type(carried) is MigrationDisplacementLedger
            else empty_migration_displacement_ledger(loop_input.agent_id)
        )
        updated = apply_migration_displacement_update(
            owner_id=loop_input.agent_id,
            tick=observation.tick,
            observation=observation,
            prior=prior,
            identity=None if snapshot is None else snapshot.social_identity,
            relationships=() if snapshot is None else tuple(snapshot.relationships),
            organization_concepts=organization_concepts,
            institution_concepts=institution_concepts,
            formal_rules=formal_rules,
            disputes=disputes,
            evidence=evidence,
            diplomacy=diplomacy,
            organized_conflict=organized_conflict,
            borders=borders,
            inbox=None if snapshot is None else snapshot.inbox,
            policy=policy,
        )
        known_destinations = tuple(
            item.destination_id
            for item in observation.exits
            if item.travel_duration_ticks is not None
        )
        biases = migration_displacement_action_biases(
            updated,
            observation=observation,
            known_destinations=known_destinations,
            policy=policy,
        )
        self._prepared_migration_displacement = updated
        self._prepared_migration_displacement_biases = dict(sorted(biases.items()))
        _LOG.debug(
            "migration_displacement_prepare_done mode=%s intents=%s routes=%s "
            "biases=%s",
            self._migration_displacement_mode.value,
            len(updated.intents),
            len(updated.routes),
            len(self._prepared_migration_displacement_biases),
        )
        return updated

    def _prepare_organization_agency(
        self,
        loop_input: CognitiveLoopInput,
        organization_concepts: object | None,
    ) -> object | None:
        """Refresh one owner's collective-agency sidecar after operations."""
        from agents.cognition.configuration import CognitionOrganizationMode
        from agents.cognition.organization_agency import (
            OrganizationAgencyLedger,
            OrganizationAgencyPolicy,
            apply_organization_agency_update,
            appraise_organization_agency_position,
            generate_organization_agency_proposal,
            track_organization_agency_implementation,
        )

        if (
            self._organization_concept_mode
            is not CognitionOrganizationMode.DETERMINISTIC
        ):
            self._prepared_organization_agency = None
            return None
        snapshot = loop_input.snapshot
        carried = (
            None if snapshot is None else getattr(snapshot, "organization_agency", None)
        )
        ledger = carried if type(carried) is OrganizationAgencyLedger else None
        policy = self._organization_agency_policy
        if type(policy) is not OrganizationAgencyPolicy:
            raise TypeError(
                "organization_agency_policy must be OrganizationAgencyPolicy"
            )
        updated = apply_organization_agency_update(
            owner_id=loop_input.agent_id,
            tick=loop_input.observation.tick,
            observation=loop_input.observation,
            prior=ledger,
            organization_concepts=organization_concepts,
            policy=policy,
        )
        updated = generate_organization_agency_proposal(
            updated,
            loop_input.observation,
            None,
            organization_concepts,
            policy,
        )
        updated = appraise_organization_agency_position(
            updated,
            loop_input.observation,
            None,
            organization_concepts,
            policy,
        )
        updated = track_organization_agency_implementation(
            updated,
            loop_input.observation,
            None,
            policy,
        )
        self._prepared_organization_agency = updated
        _LOG.debug(
            "organization_agency_carried owner_id=%s concepts=%s proposals=%s "
            "decisions=%s implementations=%s",
            loop_input.agent_id.value,
            len(updated.concepts),
            sum(len(item.proposals) for item in updated.concepts),
            sum(len(item.decisions) for item in updated.concepts),
            sum(len(item.implementations) for item in updated.concepts),
        )
        return updated

    def _prepare_office_concepts(
        self,
        loop_input: CognitiveLoopInput,
        memory: object | None,
        *,
        norms: object | None = None,
        conventions: object | None = None,
        institution_concepts: object | None = None,
    ) -> object | None:
        """Refresh one owner's subjective offices from prepared owner inputs."""
        from agents.cognition.configuration import CognitionOfficeSuccessionMode
        from agents.cognition.offices import (
            OfficeConceptLedger,
            apply_office_concept_update,
        )

        owner_id = loop_input.agent_id.value
        if (
            self._office_succession_mode
            is not CognitionOfficeSuccessionMode.DETERMINISTIC
        ):
            return None
        snapshot = loop_input.snapshot
        carried = (
            None if snapshot is None else getattr(snapshot, "office_concepts", None)
        )
        ledger = carried if type(carried) is OfficeConceptLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "office_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            return None
        from agents.cognition.configuration import CognitionMediationMode
        from agents.cognition.mediation import mediation_function_evidence

        mediation_roles = None
        if self._mediation_mode is CognitionMediationMode.DETERMINISTIC:
            mediation_roles = mediation_function_evidence(
                loop_input.observation, identity
            )
        updated = apply_office_concept_update(
            loop_input.observation,
            identity,
            ledger,
            retrieved_memory_context=memory,
            speaker_trust=_project_speaker_trust(snapshot, identity),
            policy=self._office_concept_policy,
            norms=norms,
            conventions=conventions,
            institution_concepts=institution_concepts,
            mediation_roles=mediation_roles,
        )
        _LOG.debug(
            "office_concepts_carried owner_id=%s office_count=%s",
            owner_id,
            0 if updated is None else len(updated.concepts),
        )
        return updated

    def _prepare_collective_decisions(
        self,
        loop_input: CognitiveLoopInput,
        memory: object | None,
    ) -> object | None:
        """Refresh one owner's collective decisions from prepared owner inputs."""
        from agents.cognition.collective_decisions import (
            CollectiveDecisionLedger,
            apply_collective_decision_update,
        )
        from agents.cognition.configuration import CognitionCollectiveDecisionMode

        if (
            self._collective_decision_mode
            is not CognitionCollectiveDecisionMode.DETERMINISTIC
        ):
            return None
        snapshot = loop_input.snapshot
        carried = (
            None
            if snapshot is None
            else getattr(snapshot, "collective_decisions", None)
        )
        ledger = carried if type(carried) is CollectiveDecisionLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "collective_decision_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            return None
        updated = apply_collective_decision_update(
            loop_input.observation,
            identity,
            ledger,
            retrieved_memory_context=memory,
            speaker_trust=_project_speaker_trust(snapshot, identity),
            policy=self._collective_decision_policy,
        )
        from agents.cognition.collective_decisions import (
            appraise_collective_compliance,
            generate_collective_decision_proposal,
        )

        updated = generate_collective_decision_proposal(
            updated,
            loop_input.observation,
            identity,
            policy=self._collective_decision_policy,
        )
        updated = appraise_collective_compliance(
            updated,
            loop_input.observation,
            identity,
            policy=self._collective_decision_policy,
        )
        _LOG.debug(
            "collective_decisions_carried owner_id=%s proposal_count=%s",
            loop_input.agent_id.value,
            0 if updated is None else len(updated.proposals),
        )
        return updated

    def _prepare_mediation(
        self,
        loop_input: CognitiveLoopInput,
        memory: object | None,
    ) -> object | None:
        """Refresh one owner's mediation ledger from prepared owner inputs."""
        from agents.cognition.configuration import CognitionMediationMode
        from agents.cognition.mediation import (
            MediationLedger,
            apply_mediation_update,
            generate_mediation_opportunities,
        )

        if self._mediation_mode is not CognitionMediationMode.DETERMINISTIC:
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else getattr(snapshot, "mediation", None)
        ledger = carried if type(carried) is MediationLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "mediation_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            return None
        updated = apply_mediation_update(
            loop_input.observation,
            identity,
            ledger,
            retrieved_memory_context=memory,
            speaker_trust=_project_speaker_trust(snapshot, identity),
            policy=self._mediation_policy,
        )
        updated = generate_mediation_opportunities(
            updated,
            loop_input.observation,
            identity,
            policy=self._mediation_policy,
        )
        _LOG.debug(
            "mediation_carried owner_id=%s case_count=%s",
            loop_input.agent_id.value,
            len(updated.cases),
        )
        return updated

    def _prepare_mediation_authority(
        self,
        loop_input: CognitiveLoopInput,
        mediation: object | None,
        *,
        social_norms: object | None,
        office_concepts: object | None,
        institution_concepts: object | None,
    ) -> tuple[object, ...]:
        """Project recipient-relative mediators from owner-safe sources.

        This runs after office/institution preparation so newly recognized
        mediation-function evidence can inform same-tick appraisal. Missing or
        disabled sources remain unavailable; nothing here grants authority.
        """
        from agents.cognition.configuration import CognitionMediationMode
        from agents.cognition.mediation import (
            MediationLedger,
            appraise_mediation_authority,
            mediation_context_key,
        )

        if self._mediation_mode is not CognitionMediationMode.DETERMINISTIC:
            return ()
        if type(mediation) is not MediationLedger:
            return ()
        snapshot = loop_input.snapshot
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            return ()
        actors: list[AgentId] = []
        for case in mediation.cases:
            for actor in (*case.party_ids, case.origin_id):
                if actor is not None and actor not in actors:
                    actors.append(actor)
        for recommendation in mediation.recommendations:
            for actor in (
                recommendation.originator_id,
                recommendation.proposed_actor_id,
            ):
                if actor is not None and actor not in actors:
                    actors.append(actor)
        for expression in mediation.role_expressions:
            if expression.actor_id not in actors:
                actors.append(expression.actor_id)
        context_key = mediation_context_key(loop_input.observation)
        relationships = tuple(getattr(snapshot, "relationships", ()))
        reputation = getattr(snapshot, "reputation", None)
        appraisals: list[object] = []
        for actor in actors[:8]:
            if actor == identity.owner_id:
                continue
            try:
                appraisals.append(
                    appraise_mediation_authority(
                        identity.owner_id,
                        actor,
                        context_key,
                        relationships=relationships,
                        reputation=reputation,
                        social_norms=social_norms,
                        office_concepts=office_concepts,
                        institution_concepts=institution_concepts,
                    )
                )
            except (TypeError, ValueError):
                _LOG.warning(
                    "mediation_authority_rejected reason=%s mediator_id=%s",
                    "invalid_source",
                    actor.value,
                )
        _LOG.debug(
            "mediation_authority_prepared owner_id=%s appraisal_count=%s",
            identity.owner_id.value,
            len(appraisals),
        )
        return tuple(
            sorted(
                appraisals,
                key=lambda item: getattr(
                    getattr(item, "mediator_id", None), "value", ""
                ),
            )
        )

    def _bind_bounded_experimentation(self, spec: object | None) -> None:
        """Keep caps only. Law rows stay on the world engine."""
        if spec is None:
            self._bounded_experimentation_caps = None
            self._experiment_ledger = None
            self._replication_ledger = None
            _LOG.debug("bounded_experimentation_skipped present=False")
            return
        from agents.cognition.experimentation import cognition_binding_from_spec

        binding = cognition_binding_from_spec(spec)
        self._bounded_experimentation_caps = binding
        self._experiment_ledger = None
        self._replication_ledger = None
        _LOG.info(
            "bounded_experimentation_enabled max_hypotheses=%s "
            "max_trials_per_tick=%s repeat_threshold=%s "
            "learn_into_genealogy=%s allow_provider=%s",
            binding.max_hypotheses,
            binding.max_trials_per_tick,
            binding.repeat_threshold,
            binding.learn_into_genealogy,
            binding.allow_provider,
        )

    def experiment_ledger_for(self, owner_id: object) -> ExperimentLedger | None:
        """Return this owner's ledger, or None when the channel is off."""
        if self._bounded_experimentation_caps is None:
            return None
        from agents.cognition.experimentation import (
            ExperimentLedger,
            empty_experiment_ledger,
        )
        from agents.models import AgentId

        if type(owner_id) is not AgentId:
            raise TypeError("owner_id must be AgentId")
        current = self._experiment_ledger
        if type(current) is ExperimentLedger:
            if current.owner_id != owner_id:
                raise ValueError("experiment_ledger owner_id mismatch")
            return current
        ledger = empty_experiment_ledger(owner_id, self._bounded_experimentation_caps)
        self._experiment_ledger = ledger
        return ledger

    def experiment_ledger_if_present(self) -> ExperimentLedger | None:
        """Return the current owner ledger without constructing an empty one."""

        return self._experiment_ledger

    def restore_experiment_ledger(
        self, ledger: object | None, owner_id: object | None = None
    ) -> None:
        """Install a checkpoint ledger after validating the owner when known."""

        if ledger is None:
            self._experiment_ledger = None
            return
        from agents.cognition.experimentation import (
            ExperimentLedger,
            require_owner_experiment_ledger,
        )

        if owner_id is not None:
            validated = require_owner_experiment_ledger(
                ledger, owner_id, field_name="experiment_ledger"
            )
        elif type(ledger) is ExperimentLedger:
            validated = ledger
        else:
            raise ValueError("experiment_ledger: invalid_type")
        self._experiment_ledger = validated

    def replication_ledger_if_present(self) -> object | None:
        """Return the committed replication sidecar without constructing one."""

        return self._replication_ledger

    def restore_replication_ledger(
        self, ledger: object | None, owner_id: object | None = None
    ) -> None:
        """Install a validated committed replication sidecar."""

        if ledger is None:
            self._replication_ledger = None
            return
        from agents.cognition.replication import (
            ReplicationLedger,
            require_owner_replication_ledger,
        )

        if owner_id is not None:
            validated = require_owner_replication_ledger(ledger, owner_id)
        elif type(ledger) is ReplicationLedger:
            validated = ledger
        else:
            raise ValueError("replication_ledger: invalid_type")
        self._replication_ledger = validated

    def bind_measurement(self, enabled: bool) -> None:
        """Enable or disable this owner's measurement evidence channel."""
        if type(enabled) is not bool:
            raise TypeError("enabled must be bool")
        self._measurement_enabled = enabled
        if not enabled:
            self._measurement_ledger = None

    def measurement_ledger_if_present(self) -> object | None:
        """Return the committed measurement sidecar without constructing one."""
        return self._measurement_ledger

    def restore_measurement_ledger(
        self, ledger: object | None, owner_id: object | None = None
    ) -> None:
        """Install a validated committed measurement sidecar."""
        if ledger is None:
            self._measurement_ledger = None
            return
        from agents.cognition.measurement import MeasurementLedger

        if type(ledger) is not MeasurementLedger:
            raise ValueError("measurement_ledger: invalid_type")
        if owner_id is not None and ledger.owner_id != owner_id:
            raise ValueError("measurement_ledger: owner mismatch")
        self._measurement_ledger = ledger
        self._measurement_enabled = True

    def bind_medical_beliefs(self, enabled: bool) -> None:
        """Enable or disable this owner's subjective medical-belief channel."""
        if type(enabled) is not bool:
            raise TypeError("enabled must be bool")
        self._medical_beliefs_enabled = enabled
        if not enabled:
            self._medical_belief_ledger = None

    def medical_belief_ledger_if_present(self) -> object | None:
        """Return the committed medical-belief sidecar without constructing one."""
        return self._medical_belief_ledger

    def restore_medical_belief_ledger(
        self, ledger: object | None, owner_id: object | None = None
    ) -> None:
        """Install a validated committed medical-belief sidecar."""
        if ledger is None:
            self._medical_belief_ledger = None
            return
        from agents.cognition.medical_beliefs import MedicalBeliefLedger

        if type(ledger) is not MedicalBeliefLedger:
            raise ValueError("medical_belief_ledger: invalid_type")
        if owner_id is not None and ledger.owner_id != owner_id:
            raise ValueError("medical_belief_ledger: owner mismatch")
        self._medical_belief_ledger = ledger
        self._medical_beliefs_enabled = True

    def _commons_governance_enabled(self) -> bool:
        """True only when stock selector and qualifying owner modes are present."""
        from agents.cognition.configuration import (
            CognitionFormalRuleMode,
            CognitionInstitutionConceptMode,
            CognitionSocialNormMode,
        )

        return (
            self._commons_governance_stock_ids is not None
            and self._formal_rule_mode is CognitionFormalRuleMode.DETERMINISTIC
            and self._social_norm_mode is CognitionSocialNormMode.DETERMINISTIC
            and self._institution_concept_mode
            is CognitionInstitutionConceptMode.DETERMINISTIC
        )

    def bind_commons_governance(self, stock_ids: object | None) -> None:
        """Bind or clear this owner's commons stock selector."""
        if stock_ids is None:
            self._commons_governance_stock_ids = None
            self._commons_governance_ledger = None
            _LOG.debug("commons_governance_loop_bound reason_code=disabled count=0")
            return
        from world.identifiers import EntityId

        if isinstance(stock_ids, (str, bytes)) or not isinstance(
            stock_ids, (tuple, list)
        ):
            raise TypeError("stock_ids must be a sequence of EntityId")
        stocks: list[EntityId] = []
        for index, stock_id in enumerate(stock_ids):
            if type(stock_id) is not EntityId:
                raise TypeError(f"stock_ids[{index}] must be EntityId")
            stocks.append(stock_id)
        self._commons_governance_stock_ids = tuple(stocks)
        _LOG.debug(
            "commons_governance_loop_bound reason_code=stock_selector count=%s",
            len(stocks),
        )

    def commons_governance_ledger_if_present(self) -> object | None:
        """Return the committed commons-governance sidecar without constructing one."""
        return self._commons_governance_ledger

    def restore_commons_governance_ledger(
        self, ledger: object | None, owner_id: object | None = None
    ) -> None:
        """Install a validated committed commons-governance sidecar."""
        if ledger is None:
            self._commons_governance_ledger = None
            return
        from agents.cognition.commons_governance import CommonsLedger

        if type(ledger) is not CommonsLedger:
            raise ValueError("commons_governance_ledger: invalid_type")
        if owner_id is not None and ledger.owner_id != owner_id:
            raise ValueError("commons_governance_ledger: owner mismatch")
        if self._commons_governance_stock_ids is None:
            raise ValueError("commons_governance_ledger: channel_disabled")
        self._commons_governance_ledger = ledger

    def scientific_model_ledger_if_present(self) -> object | None:
        """Return the committed predictive sidecar without constructing one."""

        return self._scientific_model_ledger

    def restore_scientific_model_ledger(
        self, ledger: object | None, owner_id: object | None = None
    ) -> None:
        """Install a validated committed predictive sidecar."""

        if ledger is None:
            self._scientific_model_ledger = None
            return
        from agents.cognition.scientific_models import ScientificModelLedger

        if type(ledger) is not ScientificModelLedger:
            raise ValueError("scientific_model_ledger: invalid_type")
        if owner_id is not None and ledger.owner_id != owner_id:
            raise ValueError("scientific_model_ledger: owner mismatch")
        self._scientific_model_ledger = ledger
        self._scientific_model_enabled = True

    def competing_theory_ledger_if_present(self) -> object | None:
        """Return the committed competing-theory sidecar without constructing one."""

        return self._competing_theory_ledger

    def restore_competing_theory_ledger(
        self, ledger: object | None, owner_id: object | None = None
    ) -> None:
        """Install another already-staged committed theory sidecar once."""

        if ledger is None:
            self._competing_theory_ledger = None
            return
        from agents.cognition.competing_theories import CompetingTheoryLedger

        if type(ledger) is not CompetingTheoryLedger:
            raise ValueError("competing_theory_ledger: invalid_type")
        if owner_id is not None and ledger.owner_id != owner_id:
            raise ValueError("competing_theory_ledger: owner mismatch")
        self._competing_theory_ledger = ledger
        self._competing_theory_enabled = True

    def _remember_experiments(
        self, loop_input: object, ledger: ExperimentLedger | None = None
    ) -> ExperimentLedger | None:
        """Score the owner's hypotheses from actor occurrences. No install."""
        if self._bounded_experimentation_caps is None:
            return ledger
        from agents.cognition.experimentation import score_remembered_experiment
        from agents.models import AgentId

        owner_id = getattr(loop_input, "agent_id", None)
        if type(owner_id) is not AgentId:
            return ledger
        observation = getattr(loop_input, "observation", None)
        current = ledger if ledger is not None else self._experiment_ledger
        if current is None or observation is None:
            return current
        tick = getattr(observation, "tick", 0)
        tick_value = tick if type(tick) is int and tick >= 0 else 0
        updated = current
        for occurrence in getattr(observation, "occurrences", ()):
            updated = score_remembered_experiment(updated, occurrence, tick=tick_value)
        return updated

    def _ingest_scientific_hypotheses(
        self,
        loop_input: object,
        ledger: ExperimentLedger | None = None,
        *,
        protected_hypothesis_ids: frozenset[str] = frozenset(),
    ) -> ExperimentLedger | None:
        """Adopt received ``hyp_v1`` claims as testimony, never as evidence."""

        from agents.cognition.configuration import (
            CognitionScientificHypothesesMode,
        )

        if (
            self._scientific_hypotheses_mode
            is not CognitionScientificHypothesesMode.DETERMINISTIC
        ):
            return ledger
        if self._bounded_experimentation_caps is None:
            return ledger
        from agents.cognition.scientific_hypothesis_communication import (
            adopt_communicated_hypothesis,
            parse_scientific_hypothesis_claim_relation,
        )
        from agents.models import AgentId

        owner_id = getattr(loop_input, "agent_id", None)
        observation = getattr(loop_input, "observation", None)
        if type(owner_id) is not AgentId or observation is None:
            return ledger
        current = ledger if ledger is not None else self._experiment_ledger
        if current is None:
            from agents.cognition.experimentation import empty_experiment_ledger

            if self._bounded_experimentation_caps is None:
                return None
            current = empty_experiment_ledger(
                owner_id, self._bounded_experimentation_caps
            )
        tick_raw = getattr(observation, "tick", 0)
        tick = tick_raw if type(tick_raw) is int and tick_raw >= 0 else 0
        updated = current
        for communication in getattr(observation, "communications", ()):
            source = getattr(
                getattr(communication, "provenance", None),
                "source_event_id",
                None,
            )
            delivery = getattr(source, "value", None)
            if type(delivery) is not str or not delivery:
                continue
            content = getattr(
                getattr(communication, "utterance", None), "content", None
            )
            for relation in getattr(content, "relations", ()):
                claim = parse_scientific_hypothesis_claim_relation(relation)
                if claim is None:
                    continue
                updated = adopt_communicated_hypothesis(
                    updated,
                    claim,
                    source_token=f"evt:{delivery}",
                    tick=tick,
                    protected_hypothesis_ids=protected_hypothesis_ids,
                )
        return updated

    def _select_scientific_hypothesis(
        self, ledger: ExperimentLedger, tick: int
    ) -> ExperimentHypothesis | None:
        """Most recent actively tested claim that was not communicated."""

        from agents.cognition.experimentation import (
            HypothesisRevisionReason,
            HypothesisSourceKind,
        )

        candidates: list[tuple[int, str, ExperimentHypothesis]] = []
        for row in ledger.hypotheses:
            if not row.active or row.source_kind is HypothesisSourceKind.COMMUNICATED:
                continue
            if any(
                revision.reason is HypothesisRevisionReason.SOURCE_ADOPTED
                for revision in row.revisions
            ):
                continue
            tested_tick: int | None = None
            for revision in reversed(row.revisions):
                if (
                    revision.reason is HypothesisRevisionReason.TEST_FORMULATED
                    and revision.tick <= tick
                ):
                    tested_tick = revision.tick
                    break
            if tested_tick is None:
                continue
            candidates.append((tested_tick, row.hypothesis_id, row))
        if not candidates:
            return None
        candidates.sort(key=lambda item: (item[0], item[1]))
        return candidates[-1][2]

    def mark_developmental_mid_run_admit(self) -> None:
        """Mark this loop as belonging to a mid-run admitted owner."""
        self._developmental_mid_run_admit = True
        _LOG.info(
            "developmental_mid_run_admit marked=%s",
            True,
        )

    def bind_developmental_entity_learning_rates(
        self, rates_by_entity: object | None
    ) -> None:
        """Bind tick-scoped objective learning_rate_by_entity (entity_id → factor)."""
        if rates_by_entity is None:
            self._developmental_entity_learning_rates = {}
            return
        if not isinstance(rates_by_entity, dict):
            raise TypeError("rates_by_entity must be a dict[str, float] or None")
        cleaned: dict[str, float] = {}
        for key, value in rates_by_entity.items():
            cleaned[str(key)] = float(value)
        self._developmental_entity_learning_rates = cleaned
        _LOG.debug(
            "developmental_entity_learning_rates_bound entity_count=%s",
            len(cleaned),
        )

    def _prepare_developmental_knowledge(
        self,
        loop_input: CognitiveLoopInput,
        *,
        advice_delta: tuple[object, ...] = (),
    ) -> object | None:
        """Carry and update owner developmental ledger when the channel is active."""
        from agents.cognition.artifacts import ArtifactInterpretationMode
        from agents.cognition.configuration import (
            CognitionBudgetMode,
            CognitionCulturalNarrativeMode,
            CognitionSemanticNamingMode,
            CognitionSkillLearningMode,
            CognitionSocialConventionMode,
            CognitionSocialNormMode,
            CognitionTeachingInteractionMode,
            CognitionWorldModelMode,
        )
        from agents.cognition.developmental_learning import (
            DevelopmentalAcquisitionContext,
            DevelopmentalKnowledgeLedger,
            apply_developmental_acquisition,
            empty_developmental_knowledge_ledger,
            resolve_developmental_applicability,
            resolve_developmental_rate_hints,
        )

        if self._developmental_learning_spec is None:
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.developmental_knowledge
        if type(carried) is DevelopmentalKnowledgeLedger:
            if carried.owner_id != loop_input.agent_id:
                _LOG.warning("developmental_carry_rejected reason=%s", "owner_mismatch")
                return None
            ledger = carried
        else:
            max_entries = int(
                getattr(
                    self._developmental_learning_spec,
                    "max_entries_per_domain",
                    256,
                )
            )
            ledger = empty_developmental_knowledge_ledger(
                loop_input.agent_id, max_entries_per_domain=max_entries
            )
        _LOG.debug(
            "developmental_knowledge_carried owner_id=%s entry_count=%s",
            loop_input.agent_id.value,
            len(ledger.entries),
        )
        entity_rate: float | None = None
        body = getattr(loop_input.observation, "self_body", None)
        entity = getattr(body, "entity_id", None) if body is not None else None
        entity_token = getattr(entity, "value", None) if entity is not None else None
        if isinstance(entity_token, str):
            entity_rate = self._developmental_entity_learning_rates.get(entity_token)
        lifecycle_factor, learning_rate_zero = resolve_developmental_rate_hints(
            loop_input.observation,
            stage_learning_rates=self._developmental_stage_learning_rates,
            entity_learning_rate=entity_rate,
        )
        applicability = str(
            getattr(
                self._developmental_learning_spec,
                "applicability",
                "mid_run_new_agents",
            )
        )
        applicable = resolve_developmental_applicability(
            applicability=applicability,
            observation=loop_input.observation,
            mid_run_admit=self._developmental_mid_run_admit,
        )
        budget_enforced = self._cognitive_budget_mode is CognitionBudgetMode.ENFORCED
        context = DevelopmentalAcquisitionContext(
            lifecycle_factor=lifecycle_factor,
            learning_rate_zero=learning_rate_zero,
            budget_enforced=budget_enforced,
            budget_ledger=self._tick_budget_ledger if budget_enforced else None,
            predictive_world_model=(
                self._world_model_mode is CognitionWorldModelMode.ENABLED
            ),
            skill_learning_on=(
                self._skill_learning_mode is CognitionSkillLearningMode.DETERMINISTIC
            ),
            teaching_on=(
                self._teaching_mode is CognitionTeachingInteractionMode.DETERMINISTIC
            ),
            semantic_naming_on=(
                self._semantic_naming_mode is CognitionSemanticNamingMode.DETERMINISTIC
            ),
            social_norm_on=(
                self._social_norm_mode is CognitionSocialNormMode.DETERMINISTIC
            ),
            social_convention_on=(
                self._social_convention_mode
                is CognitionSocialConventionMode.DETERMINISTIC
            ),
            cultural_narrative_on=(
                self._cultural_narrative_mode
                is CognitionCulturalNarrativeMode.DETERMINISTIC
            ),
            artifact_interpretation_on=(
                self._artifact_interpretation_mode
                is ArtifactInterpretationMode.DETERMINISTIC
            ),
            advice_delta=advice_delta,
            applicable=applicable,
        )
        result = apply_developmental_acquisition(
            ledger,
            spec=self._developmental_learning_spec,
            observation=loop_input.observation,
            context=context,
        )
        # Audits harvested later (Task 12); keep result ledger for carry.
        self._last_developmental_audits = result.audits
        return result.ledger

    def _prepare_mentorship(
        self,
        loop_input: object,
        *,
        advice_delta: tuple[object, ...] = (),
        semantic_naming: object | None = None,
        social_conventions: object | None = None,
        cultural_narratives: object | None = None,
    ) -> object | None:
        """Carry or mint an owner-scoped mentorship ledger when channel is on."""
        from agents.cognition.configuration import (
            CognitionCulturalNarrativeMode,
            CognitionSemanticNamingMode,
            CognitionSocialConventionMode,
            CognitionWorldModelMode,
        )
        from agents.cognition.developmental_learning import (
            resolve_developmental_applicability,
        )
        from agents.cognition.mentorship import (
            MentorshipLedger,
            apply_mentorship_content_kind_adapters,
            apply_mentorship_from_teaching,
            collect_mentorship_adapter_keys,
            decay_mentorship_bonds,
            empty_mentorship_ledger,
            require_owner_mentorship,
        )

        if self._mentorship_spec is None:
            self._last_mentorship_audits = ()
            return None
        snapshot = getattr(loop_input, "snapshot", None)
        carried = None if snapshot is None else getattr(snapshot, "mentorship", None)
        owner_id = getattr(loop_input, "agent_id", None)
        if owner_id is None:
            observation = getattr(loop_input, "observation", None)
            owner_id = getattr(observation, "agent_id", None)
        from agents.models import AgentId

        if not isinstance(owner_id, AgentId):
            raise TypeError("mentorship owner_id must be AgentId")
        if carried is None:
            max_bonds = int(getattr(self._mentorship_spec, "max_bonds_per_owner", 64))
            max_lineage = int(
                getattr(self._mentorship_spec, "max_lineage_entries_per_owner", 256)
            )
            ledger = empty_mentorship_ledger(
                owner_id, max_bonds=max_bonds, max_lineage_entries=max_lineage
            )
        else:
            require_owner_mentorship(
                carried, owner_id, field_name="loop_input.snapshot.mentorship"
            )
            if type(carried) is not MentorshipLedger:
                raise TypeError("mentorship must be MentorshipLedger")
            ledger = carried
        observation = getattr(loop_input, "observation", None)
        applicability = str(
            getattr(self._mentorship_spec, "applicability", "all_live_agents")
        )
        mid_run = bool(getattr(self, "_developmental_mid_run_admit", False))
        applicable = resolve_developmental_applicability(
            applicability=applicability,
            observation=observation,
            mid_run_admit=mid_run,
        )
        developmental_on = self._developmental_learning_spec is not None
        teacher_present = any(
            getattr(row, "source_agent_id", None) is not None for row in advice_delta
        )
        _LOG.debug(
            "mentorship_developmental_compose developmental_on=%s mentorship_on=%s "
            "teacher_present=%s",
            developmental_on,
            True,
            teacher_present,
        )
        if not applicable:
            self._last_mentorship_audits = ()
            _LOG.debug(
                "mentorship_applicability_skip owner_id=%s reason_code=%s",
                getattr(owner_id, "value", owner_id),
                "not_applicable",
            )
            return ledger
        tick = int(getattr(observation, "tick", 0))
        bond_policy = getattr(self._mentorship_spec, "bond_policy", None)
        lineage_policy = getattr(self._mentorship_spec, "lineage_policy", None)
        enabled = tuple(getattr(self._mentorship_spec, "enabled_content_kinds", ()))
        audits: list[object] = []
        if advice_delta and bond_policy is not None and lineage_policy is not None:
            ledger, teaching_audits = apply_mentorship_from_teaching(
                ledger,
                enabled_content_kinds=enabled,
                advice_delta=advice_delta,
                tick=tick,
                bond_policy=bond_policy,
                lineage_policy=lineage_policy,
            )
            audits.extend(teaching_audits)
        naming_on = (
            self._semantic_naming_mode is CognitionSemanticNamingMode.DETERMINISTIC
        )
        convention_on = (
            self._social_convention_mode is CognitionSocialConventionMode.DETERMINISTIC
        )
        narrative_on = (
            self._cultural_narrative_mode
            is CognitionCulturalNarrativeMode.DETERMINISTIC
        )
        predictive_on = self._world_model_mode is CognitionWorldModelMode.ENABLED
        adapter_keys = collect_mentorship_adapter_keys(
            observation=observation,
            advice_delta=advice_delta,
            semantic_naming=semantic_naming,
            social_conventions=social_conventions,
            cultural_narratives=cultural_narratives,
        )
        ledger, adapter_audits = apply_mentorship_content_kind_adapters(
            ledger,
            enabled_content_kinds=enabled,
            tick=tick,
            semantic_naming_on=naming_on,
            social_convention_on=convention_on,
            cultural_narrative_on=narrative_on,
            predictive_world_model=predictive_on,
            belief_claim_keys=adapter_keys["belief_claim_keys"],
            causal_claim_keys=adapter_keys["causal_claim_keys"],
            naming_keys=adapter_keys["naming_keys"],
            convention_keys=adapter_keys["convention_keys"],
            story_keys=adapter_keys["story_keys"],
            bond_policy=bond_policy,
            lineage_policy=lineage_policy,
        )
        audits.extend(adapter_audits)
        decay = (
            float(getattr(bond_policy, "decay_per_tick", 0.0)) if bond_policy else 0.0
        )
        if decay > 0.0:
            ledger = decay_mentorship_bonds(ledger, tick=tick, decay_per_tick=decay)
        self._last_mentorship_audits = tuple(audits)
        _LOG.debug(
            "mentorship_carried owner_id=%s bond_count=%s lineage_count=%s",
            getattr(owner_id, "value", owner_id),
            len(ledger.bonds),
            len(ledger.lineage),
        )
        return ledger

    def _prepare_cultural_features(
        self,
        loop_input: object,
        *,
        advice_delta: tuple[object, ...] = (),
        semantic_naming: object | None = None,
        social_conventions: object | None = None,
        cultural_narratives: object | None = None,
        social_norms: object | None = None,
        artifact_interpretations: object | None = None,
    ) -> object | None:
        """Carry or mint cultural beliefs from public evidence when channel is on."""
        from agents.cognition.artifacts import ArtifactInterpretationMode
        from agents.cognition.configuration import (
            CognitionCulturalNarrativeMode,
            CognitionSemanticNamingMode,
            CognitionSocialConventionMode,
            CognitionSocialNormMode,
            CognitionTeachingInteractionMode,
        )
        from agents.cognition.cultural_features import (
            CulturalFeatureLedger,
            apply_cultural_feature_channel_uptake,
            apply_cultural_feature_compose_adapters,
            apply_cultural_feature_from_teaching,
            collect_cultural_feature_compose_keys,
            collect_cultural_feature_public_cues,
            empty_cultural_feature_ledger,
            log_unsatisfiable_feature_kinds,
            require_owner_cultural_features,
        )
        from agents.cognition.developmental_learning import (
            resolve_developmental_applicability,
        )
        from agents.models import AgentId

        if self._cultural_features_spec is None:
            self._last_cultural_feature_audits = ()
            return None
        snapshot = getattr(loop_input, "snapshot", None)
        carried = (
            None if snapshot is None else getattr(snapshot, "cultural_features", None)
        )
        owner_id = getattr(loop_input, "agent_id", None)
        if type(owner_id) is not AgentId:
            raise TypeError("loop_input.agent_id must be AgentId")
        if carried is None:
            max_beliefs = int(
                getattr(self._cultural_features_spec, "max_beliefs_per_owner", 64)
            )
            max_refs = int(
                getattr(self._cultural_features_spec, "max_evidence_refs", 16)
            )
            ledger = empty_cultural_feature_ledger(
                owner_id, max_beliefs=max_beliefs, max_evidence_refs=max_refs
            )
        else:
            require_owner_cultural_features(
                carried,
                owner_id,
                field_name="loop_input.snapshot.cultural_features",
            )
            if type(carried) is not CulturalFeatureLedger:
                raise TypeError("cultural_features must be CulturalFeatureLedger")
            ledger = carried
        observation = getattr(loop_input, "observation", None)
        applicability = str(
            getattr(self._cultural_features_spec, "applicability", "all_live_agents")
        )
        mid_run = bool(getattr(self, "_developmental_mid_run_admit", False))
        applicable = resolve_developmental_applicability(
            applicability=applicability,
            observation=observation,
            mid_run_admit=mid_run,
        )
        if not applicable:
            self._last_cultural_feature_audits = ()
            return ledger
        spec = self._cultural_features_spec
        enabled_kinds = tuple(getattr(spec, "enabled_feature_kinds", ()))
        enabled_channels = tuple(getattr(spec, "enabled_provenance_channels", ()))
        uptake_compose = getattr(spec, "uptake_compose", None)
        tick = int(getattr(observation, "tick", 0))
        naming_on = (
            self._semantic_naming_mode is CognitionSemanticNamingMode.DETERMINISTIC
        )
        convention_on = (
            self._social_convention_mode is CognitionSocialConventionMode.DETERMINISTIC
        )
        narrative_on = (
            self._cultural_narrative_mode
            is CognitionCulturalNarrativeMode.DETERMINISTIC
        )
        norms_on = self._social_norm_mode is CognitionSocialNormMode.DETERMINISTIC
        artifacts_on = (
            self._artifact_interpretation_mode
            is ArtifactInterpretationMode.DETERMINISTIC
        )
        repositories_on = artifacts_on and self._knowledge_repositories_active
        teaching_on = (
            self._teaching_mode is CognitionTeachingInteractionMode.DETERMINISTIC
        )
        mentorship_on = self._mentorship_spec is not None
        if uptake_compose is not None:
            log_unsatisfiable_feature_kinds(
                enabled_feature_kinds=enabled_kinds,
                enabled_provenance_channels=enabled_channels,
                uptake_compose=uptake_compose,
                naming_mode_on=naming_on,
                narrative_mode_on=narrative_on,
                norms_mode_on=norms_on,
                conventions_mode_on=convention_on,
                artifacts_mode_on=artifacts_on,
                repositories_mode_on=repositories_on,
                teaching_mode_on=teaching_on,
                mentorship_channel_on=mentorship_on,
            )
        audits: list[object] = []
        cues = collect_cultural_feature_public_cues(observation)
        ledger, channel_audits = apply_cultural_feature_channel_uptake(
            ledger,
            enabled_feature_kinds=enabled_kinds,
            enabled_provenance_channels=enabled_channels,
            cues=cues,
            tick=tick,
        )
        audits.extend(channel_audits)
        if uptake_compose is not None:
            ledger, teaching_audits = apply_cultural_feature_from_teaching(
                ledger,
                enabled_feature_kinds=enabled_kinds,
                enabled_provenance_channels=enabled_channels,
                advice_delta=advice_delta,
                tick=tick,
                teaching_compose_on=bool(getattr(uptake_compose, "teaching", False)),
                teaching_mode_on=teaching_on,
                mentorship_compose_on=bool(
                    getattr(uptake_compose, "mentorship", False)
                ),
                mentorship_channel_on=mentorship_on,
            )
            audits.extend(teaching_audits)
            compose_keys = collect_cultural_feature_compose_keys(
                semantic_naming=semantic_naming,
                cultural_narratives=cultural_narratives,
                social_norms=social_norms,
                social_conventions=social_conventions,
                artifact_interpretations=artifact_interpretations,
                observation=observation,
            )
            ledger, adapter_audits = apply_cultural_feature_compose_adapters(
                ledger,
                enabled_feature_kinds=enabled_kinds,
                enabled_provenance_channels=enabled_channels,
                tick=tick,
                uptake_compose=uptake_compose,
                naming_mode_on=naming_on,
                narrative_mode_on=narrative_on,
                norms_mode_on=norms_on,
                conventions_mode_on=convention_on,
                artifacts_mode_on=artifacts_on,
                repositories_mode_on=repositories_on,
                naming_keys=compose_keys["naming_keys"],
                narrative_keys=compose_keys["narrative_keys"],
                norm_keys=compose_keys["norm_keys"],
                convention_keys=compose_keys["convention_keys"],
                artifact_keys=compose_keys["artifact_keys"],
                repository_keys=compose_keys["repository_keys"],
            )
            audits.extend(adapter_audits)
        self._last_cultural_feature_audits = tuple(audits)
        _LOG.debug(
            "cultural_features_carried owner_id=%s belief_count=%s audit_count=%s",
            owner_id.value,
            len(ledger.beliefs),
            len(audits),
        )
        return ledger

    def _prepare_practical_knowledge(
        self,
        loop_input: object,
        *,
        advice_delta: tuple[object, ...] = (),
        artifact_interpretations: object | None = None,
    ) -> object | None:
        """Carry or mint practical-knowledge ledger when genealogy channel is on."""
        from agents.cognition.artifacts import ArtifactInterpretationMode
        from agents.cognition.configuration import CognitionTeachingInteractionMode
        from agents.cognition.developmental_learning import (
            resolve_developmental_applicability,
        )
        from agents.cognition.practical_knowledge import (
            PracticalKnowledgeLedger,
            apply_practical_knowledge_compose,
            empty_practical_knowledge_ledger,
            require_owner_practical_knowledge,
        )
        from agents.models import AgentId

        if self._knowledge_genealogy_spec is None:
            self._last_practical_knowledge_audits = ()
            return None
        snapshot = getattr(loop_input, "snapshot", None)
        carried = (
            None if snapshot is None else getattr(snapshot, "practical_knowledge", None)
        )
        owner_id = getattr(loop_input, "agent_id", None)
        if type(owner_id) is not AgentId:
            raise TypeError("loop_input.agent_id must be AgentId")
        lineage = getattr(self._knowledge_genealogy_spec, "lineage_policy", None)
        if lineage is None:
            raise TypeError("knowledge_genealogy_spec.lineage_policy required")
        max_entries = int(getattr(lineage, "max_entries_per_owner", 64))
        max_parent_ids = int(getattr(lineage, "max_parent_ids", 4))
        max_hop_depth = int(getattr(lineage, "max_hop_depth", 16))
        max_refs = int(getattr(self._knowledge_genealogy_spec, "max_evidence_refs", 8))
        if carried is None:
            ledger = empty_practical_knowledge_ledger(
                owner_id,
                max_entries=max_entries,
                max_parent_ids=max_parent_ids,
                max_hop_depth=max_hop_depth,
                max_evidence_refs=max_refs,
            )
            _LOG.debug(
                "practical_knowledge_prepare owner_id=%s entry_count=%s "
                "reason=empty_synthesize",
                owner_id.value,
                0,
            )
        else:
            require_owner_practical_knowledge(
                carried,
                owner_id,
                field_name="loop_input.snapshot.practical_knowledge",
            )
            if type(carried) is not PracticalKnowledgeLedger:
                raise TypeError("practical_knowledge must be PracticalKnowledgeLedger")
            ledger = carried
            _LOG.debug(
                "practical_knowledge_prepare owner_id=%s entry_count=%s reason=carry",
                owner_id.value,
                len(ledger.entries),
            )
        observation = getattr(loop_input, "observation", None)
        applicability = str(
            getattr(self._knowledge_genealogy_spec, "applicability", "all_live_agents")
        )
        mid_run = bool(getattr(self, "_developmental_mid_run_admit", False))
        applicable = resolve_developmental_applicability(
            applicability=applicability,
            observation=observation,
            mid_run_admit=mid_run,
        )
        if not applicable:
            self._last_practical_knowledge_audits = ()
            return ledger
        uptake = getattr(self._knowledge_genealogy_spec, "uptake_compose", None)
        enabled_kinds = tuple(
            getattr(self._knowledge_genealogy_spec, "enabled_kinds", ())
        )
        tick = int(getattr(observation, "tick", 0))
        teaching_on = (
            self._teaching_mode is CognitionTeachingInteractionMode.DETERMINISTIC
        )
        mentorship_on = self._mentorship_spec is not None
        artifacts_on = (
            self._artifact_interpretation_mode
            is ArtifactInterpretationMode.DETERMINISTIC
        )
        durable_on = bool(self._durable_records_active)
        repositories_on = artifacts_on and bool(self._knowledge_repositories_active)
        developmental_on = self._developmental_learning_spec is not None
        memory_token = (
            f"{type(self._memory).__module__}.{type(self._memory).__name__}".lower()
        )
        reconstructive_on = "reconstruc" in memory_token
        ledger, audits = apply_practical_knowledge_compose(
            ledger,
            enabled_kinds=enabled_kinds,
            tick=tick,
            uptake_compose=uptake,
            observation=observation,
            advice_delta=advice_delta,
            artifact_interpretations=artifact_interpretations,
            developmental_audits=tuple(self._last_developmental_audits),
            teaching_mode_on=teaching_on,
            mentorship_channel_on=mentorship_on,
            artifacts_on=artifacts_on,
            durable_on=durable_on,
            repositories_on=repositories_on,
            reconstructive_memory_on=reconstructive_on,
            developmental_channel_on=developmental_on,
        )
        self._last_practical_knowledge_audits = tuple(audits)
        _LOG.debug(
            "practical_knowledge_carried owner_id=%s entry_count=%s audit_count=%s",
            owner_id.value,
            len(ledger.entries),
            len(audits),
        )
        return ledger

    def _prepare_cultural_narratives(
        self,
        loop_input: CognitiveLoopInput,
        *,
        artifact_interpretations: object | None = None,
        retrieve_context: object | None = None,
    ) -> object | None:
        """Refresh one owner's narrative ledger. Disabled mode leaves it absent."""
        from agents.cognition.configuration import CognitionCulturalNarrativeMode
        from agents.cognition.cultural_narratives import (
            NarrativeLedger,
            apply_narrative_update,
        )

        owner_id = loop_input.agent_id.value
        if (
            self._cultural_narrative_mode
            is not CognitionCulturalNarrativeMode.DETERMINISTIC
        ):
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.cultural_narratives
        ledger = carried if type(carried) is NarrativeLedger else None
        identity = None if snapshot is None else snapshot.social_identity
        if snapshot is None or identity is None:
            _LOG.warning(
                "narrative_carry_rejected reason=%s",
                "invalid_type" if snapshot is None else "owner_mismatch",
            )
            return None
        cues = _build_narrative_cue_summary(
            artifact_interpretations=artifact_interpretations,
            retrieve_context=retrieve_context,
            observation=loop_input.observation,
            durable_records_active=self._durable_records_active,
        )
        memories = () if snapshot is None else snapshot.memories
        updated = apply_narrative_update(
            observation=loop_input.observation,
            identity=identity,
            previous=ledger,
            memories=memories,
            cues=cues,
            policy=self._cultural_narrative_policy,
        )
        _LOG.debug(
            "cultural_narratives_carried owner_id=%s variant_count=%s",
            owner_id,
            0 if updated is None else len(updated.variants),
        )
        return updated

    def _narrative_communicate_penalties(
        self,
        loop_input: CognitiveLoopInput,
        ledger: object | None,
        futures: object,
    ) -> dict[str, float] | None:
        """Prefer an existing communicate future for a speakable narrative."""
        from agents.cognition.configuration import CognitionCulturalNarrativeMode
        from agents.cognition.cultural_narratives import (
            narrative_communicate_penalties,
        )

        if (
            self._cultural_narrative_mode
            is not CognitionCulturalNarrativeMode.DETERMINISTIC
            or ledger is None
        ):
            return None
        penalties = narrative_communicate_penalties(
            ledger,
            getattr(futures, "futures", ()),
            tick=loop_input.observation.tick,
            mode=self._cultural_narrative_mode,
            policy=self._cultural_narrative_policy,
        )
        mapped = dict(penalties)
        _LOG.debug("narrative_penalty_applied future_count=%s", len(mapped))
        return mapped

    def _naming_communicate_penalties(
        self,
        loop_input: CognitiveLoopInput,
        ledger: object | None,
        futures: object,
    ) -> dict[str, float] | None:
        """Prefer an existing communicate future for a speakable label."""
        from agents.cognition.configuration import CognitionSemanticNamingMode
        from agents.cognition.semantic_naming import naming_communicate_penalties

        if (
            self._semantic_naming_mode is not CognitionSemanticNamingMode.DETERMINISTIC
            or ledger is None
        ):
            return None
        penalties = naming_communicate_penalties(
            ledger,
            getattr(futures, "futures", ()),
            tick=loop_input.observation.tick,
            mode=self._semantic_naming_mode,
            policy=self._semantic_naming_policy,
        )
        mapped = dict(penalties)
        _LOG.debug(
            "naming_penalty_applied future_count=%s",
            len(mapped),
        )
        return mapped

    def _artifact_inscribe_penalties(
        self,
        loop_input: CognitiveLoopInput,
        futures: object,
    ) -> dict[str, float] | None:
        """Prefer depositing a note when alone with a communicate future."""
        from agents.cognition.artifacts import (
            ArtifactInterpretationMode,
            artifact_inscribe_penalties,
        )

        if self._artifact_interpretation_mode is not (
            ArtifactInterpretationMode.DETERMINISTIC
        ):
            return None
        snapshot = loop_input.snapshot
        inbox = () if snapshot is None else snapshot.inbox
        penalties = artifact_inscribe_penalties(
            loop_input.observation,
            getattr(futures, "futures", ()),
            mode=self._artifact_interpretation_mode,
            inbox=inbox,
        )
        mapped = dict(penalties)
        _LOG.debug(
            "artifact_inscribe_penalty_applied future_count=%s",
            len(mapped),
        )
        return mapped

    def _social_norm_penalties(
        self,
        loop_input: CognitiveLoopInput,
        ledger: object | None,
        futures: object,
    ) -> tuple[object, dict[str, float]] | None:
        """Select responses once futures exist. Disabled callers pass ``None``."""
        from agents.cognition.configuration import CognitionSocialNormMode
        from agents.cognition.social_norms import norm_response_penalties

        if (
            self._social_norm_mode is not CognitionSocialNormMode.DETERMINISTIC
            or ledger is None
        ):
            return None
        snapshot = loop_input.snapshot
        body = loop_input.observation.self_body
        result = norm_response_penalties(
            ledger,
            loop_input.observation,
            getattr(futures, "futures", ()),
            0.0 if body is None else body.hunger.value,
            0.0 if body is None else body.thirst.value,
            identity=None if snapshot is None else snapshot.social_identity,
            relationships=() if snapshot is None else snapshot.relationships,
            mode=self._social_norm_mode,
        )
        updated = ledger if result.ledger is None else result.ledger
        return updated, result.as_dict()

    def _append_norm_trust(
        self,
        proposal: CognitiveLoopProposal,
        updates: tuple[object, ...],
    ) -> tuple[object, ...]:
        """Queue one trust revision when reduced_trust was applied."""
        from agents.cognition.configuration import CognitionSocialNormMode
        from agents.cognition.models import MemoryUpdateIntent, MemoryUpdateKind
        from social.relationships import (
            DEFAULT_RELATIONSHIP_POLICY,
            RelationshipInteractionSignal,
            RelationshipRevisionRequest,
            RelationshipSignalKind,
        )

        if self._social_norm_mode is not CognitionSocialNormMode.DETERMINISTIC:
            return updates
        ledger = proposal.social_norms
        requests = () if ledger is None else getattr(ledger, "trust_requests", ())
        if not requests:
            return updates
        owner = proposal.agent_id
        tick = proposal.loop_input.observation.tick
        extra: list[MemoryUpdateIntent] = []
        for request in requests:
            target = request.target_id
            material = f"{owner.value}|{target.value}|{tick}".encode()
            digest = hashlib.sha256(material).hexdigest()
            signal = RelationshipInteractionSignal(
                counterpart_id=target,
                kind=RelationshipSignalKind.CONTRADICTION_RECEIVED,
                strength=1.0,
                memory_ref=digest,
                lineage_root_ref=digest,
                source_tick=tick,
            )
            extra.append(
                MemoryUpdateIntent(
                    owner_id=owner,
                    kind=MemoryUpdateKind.REVISE_RELATIONSHIP,
                    relationship_revision=RelationshipRevisionRequest(
                        source_id=owner,
                        target_id=target,
                        operation_id=digest,
                        logical_tick=tick,
                        signals=(signal,),
                        policy=DEFAULT_RELATIONSHIP_POLICY.as_ref(),
                    ),
                )
            )
        return updates + tuple(extra)

    def _append_commitment_memory(
        self,
        proposal: CognitiveLoopProposal,
        updates: tuple[object, ...],
    ) -> tuple[object, ...]:
        """Queue WRITE_MEMORY for commitment rows this owner just adopted."""
        from agents.cognition.structured_commitments import (
            StructuredCommitmentLedger,
            commitment_memory_intents,
        )

        if not self._structured_commitments_active:
            return updates
        ledger = proposal.structured_commitments
        if type(ledger) is not StructuredCommitmentLedger:
            return updates
        extra = commitment_memory_intents(
            proposal.agent_id,
            proposal.loop_input.observation,
            ledger,
            updates,
        )
        return updates + extra

    def _fold_commitment_consequences(
        self,
        loop_input: CognitiveLoopInput,
        ledger: object | None,
        reputation: object | None,
        norms: object | None,
    ) -> tuple[object | None, object | None, object | None]:
        """Apply sanction, reliability, and norm notes. No world command."""
        from agents.cognition.configuration import (
            CognitionReputationMode,
            CognitionSocialNormMode,
        )
        from agents.cognition.reputation import (
            ReputationLedger,
            note_remembered_reliability,
        )
        from agents.cognition.social_norms import (
            NormLedger,
            note_reciprocal_commitment_evidence,
        )
        from agents.cognition.structured_commitments import (
            StructuredCommitmentLedger,
            apply_commitment_sanction,
            commitment_social_requests,
        )

        if not self._structured_commitments_active:
            return ledger, reputation, norms
        if type(ledger) is not StructuredCommitmentLedger:
            return ledger, reputation, norms
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.structured_commitments
        before = carried if type(carried) is StructuredCommitmentLedger else None
        reputation_on = self._reputation_mode is CognitionReputationMode.DETERMINISTIC
        norms_on = self._social_norm_mode is CognitionSocialNormMode.DETERMINISTIC
        requests = commitment_social_requests(
            loop_input.observation.observer_id.value,
            before,
            ledger,
            reputation_on=reputation_on,
            norms_on=norms_on,
        )
        tick = loop_input.observation.tick
        for request in requests:
            if request.channel == "sanction" and request.sanction != "none":
                ledger = apply_commitment_sanction(
                    ledger, request.local_id, request.sanction
                )
            elif (
                request.channel == "reputation"
                and request.reliability_delta is not None
            ):
                target = self._commitment_agent(request.target_id)
                if target is None or type(reputation) is not ReputationLedger:
                    _LOG.debug("commitment_reliability_dropped reason=unresolved")
                    continue
                reputation = note_remembered_reliability(
                    reputation,
                    target_id=target,
                    delta=request.reliability_delta,
                    lineage=(f"commitment:{request.local_id}:{request.signal}:{tick}"),
                    tick=tick,
                )
            elif request.channel == "norm":
                target = self._commitment_agent(request.target_id)
                if target is None or type(norms) is not NormLedger:
                    _LOG.debug("commitment_norm_dropped reason=unresolved")
                    continue
                norms = note_reciprocal_commitment_evidence(
                    norms,
                    loop_input.agent_id,
                    target,
                    lineage=(f"commitment:{request.local_id}:{request.signal}:{tick}"),
                    tick=tick,
                )
        return ledger, reputation, norms

    def _commitment_agent(self, entity_id: str) -> AgentId | None:
        from agents.models import AgentId
        from world.identifiers import EntityId

        resolver = getattr(self._memory_updates, "_resolve_counterpart", None)
        if callable(resolver):
            resolved = resolver(EntityId(entity_id))
            return resolved if type(resolved) is AgentId else None
        return AgentId(entity_id)

    def _append_commitment_relationships(
        self,
        proposal: CognitiveLoopProposal,
        updates: tuple[object, ...],
    ) -> tuple[object, ...]:
        """Queue relationship revisions for commitment status changes."""
        from agents.cognition.configuration import (
            CognitionReputationMode,
            CognitionSocialNormMode,
        )
        from agents.cognition.models import MemoryUpdateIntent, MemoryUpdateKind
        from agents.cognition.structured_commitments import (
            StructuredCommitmentLedger,
            commitment_social_requests,
        )
        from social.relationships import (
            DEFAULT_RELATIONSHIP_POLICY,
            RelationshipInteractionSignal,
            RelationshipRevisionRequest,
            RelationshipSignalKind,
        )

        if not self._structured_commitments_active:
            return updates
        ledger = proposal.structured_commitments
        if type(ledger) is not StructuredCommitmentLedger:
            return updates
        snapshot = proposal.loop_input.snapshot
        carried = None if snapshot is None else snapshot.structured_commitments
        before = carried if type(carried) is StructuredCommitmentLedger else None
        requests = commitment_social_requests(
            proposal.loop_input.observation.observer_id.value,
            before,
            ledger,
            reputation_on=(
                self._reputation_mode is CognitionReputationMode.DETERMINISTIC
            ),
            norms_on=(self._social_norm_mode is CognitionSocialNormMode.DETERMINISTIC),
        )
        owner = proposal.agent_id
        tick = proposal.loop_input.observation.tick
        kinds = {item.value: item for item in RelationshipSignalKind}
        extra: list[MemoryUpdateIntent] = []
        for request in requests:
            if request.channel != "relationship":
                continue
            target = self._commitment_agent(request.target_id)
            kind = kinds.get(request.signal)
            if target is None or kind is None or target == owner:
                _LOG.debug(
                    "commitment_consequence channel=relationship signal=unresolved"
                )
                continue
            material = (
                f"{owner.value}|{target.value}|{request.local_id}|{tick}"
            ).encode()
            digest = hashlib.sha256(material).hexdigest()
            extra.append(
                MemoryUpdateIntent(
                    owner_id=owner,
                    kind=MemoryUpdateKind.REVISE_RELATIONSHIP,
                    relationship_revision=RelationshipRevisionRequest(
                        source_id=owner,
                        target_id=target,
                        operation_id=digest,
                        logical_tick=tick,
                        signals=(
                            RelationshipInteractionSignal(
                                counterpart_id=target,
                                kind=kind,
                                strength=1.0,
                                memory_ref=digest,
                                lineage_root_ref=digest,
                                source_tick=tick,
                            ),
                        ),
                        policy=DEFAULT_RELATIONSHIP_POLICY.as_ref(),
                    ),
                )
            )
        return updates + tuple(extra)

    def _annotate_claim_violations(
        self,
        proposal: CognitiveLoopProposal,
        updates: tuple[object, ...],
    ) -> tuple[object, ...]:
        """Attach ``violated`` only when this tick recorded breach evidence."""
        from agents.cognition.configuration import CognitionTerritorialClaimMode
        from agents.cognition.memory import with_violation_relation
        from agents.cognition.models import MemoryUpdateIntent, MemoryUpdateKind
        from agents.cognition.territorial import ClaimChannel, TerritorialClaimLedger

        if self._territorial_claim_mode is not (
            CognitionTerritorialClaimMode.DETERMINISTIC
        ):
            return updates
        ledger = proposal.territorial_claims
        if type(ledger) is not TerritorialClaimLedger:
            return updates
        observation = proposal.loop_input.observation
        by_event: dict[str, list[EntityId]] = {}
        for claim in ledger.claims:
            for item in claim.evidence:
                if (
                    item.channel is not ClaimChannel.VIOLATION
                    or item.tick != observation.tick
                ):
                    continue
                by_event.setdefault(item.lineage_ref, []).append(claim.target_entity_id)
        if not by_event:
            return updates
        occurrences = {
            occurrence.provenance.source_event_id.value: occurrence.actor_id
            for occurrence in observation.occurrences
            if occurrence.provenance.source_event_id is not None
            and occurrence.actor_id is not None
        }
        annotated: list[object] = []
        for update in updates:
            if (
                type(update) is not MemoryUpdateIntent
                or update.kind is not MemoryUpdateKind.WRITE_MEMORY
                or update.memory is None
            ):
                annotated.append(update)
                continue
            source = update.memory.provenance.observed_source_id
            if source is None or source.value not in by_event:
                annotated.append(update)
                continue
            actor = occurrences.get(source.value)
            if actor is None:
                annotated.append(update)
                continue
            trace = update.memory
            for target in by_event[source.value]:
                trace = with_violation_relation(
                    trace,
                    subject_entity_id=actor,
                    object_entity_id=target,
                )
            annotated.append(
                MemoryUpdateIntent(
                    owner_id=update.owner_id,
                    kind=update.kind,
                    memory=trace,
                )
            )
        return tuple(annotated)

    def _prepare_competence(
        self, loop_input: CognitiveLoopInput, memory: object
    ) -> CompetenceSelfModel | None:
        from agents.cognition.competence import (
            CompetenceSelfModel,
            empty_competence_model,
            update_competence,
        )
        from agents.cognition.configuration import CognitionSkillLearningMode

        if self._skill_learning_mode is not CognitionSkillLearningMode.DETERMINISTIC:
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.competence_model
        model = (
            carried
            if isinstance(carried, CompetenceSelfModel)
            else empty_competence_model(loop_input.agent_id)
        )
        reconstructions = tuple(getattr(memory, "reconstructions", ()))
        return update_competence(
            model,
            loop_input.observation,
            reconstructions,
            cast("CompetenceBeliefPolicy", self._competence_policy),
        )

    def _prepare_recipe_beliefs(
        self, loop_input: CognitiveLoopInput
    ) -> RecipeBeliefSet | None:
        from agents.cognition.production import (
            ProductionKnowledgeMode,
            update_recipe_beliefs,
        )

        if self._production_knowledge_mode is not ProductionKnowledgeMode.DETERMINISTIC:
            return None
        snapshot = loop_input.snapshot
        carried = (
            None if snapshot is None else getattr(snapshot, "recipe_beliefs", None)
        )
        return update_recipe_beliefs(
            carried,
            owner_id=loop_input.agent_id,
            observation=loop_input.observation,
        )

    def _prepare_teaching(
        self, loop_input: CognitiveLoopInput, competence: CompetenceSelfModel | None
    ) -> tuple[CompetenceSelfModel | None, object | None]:
        from agents.cognition.competence import empty_competence_model
        from agents.cognition.configuration import CognitionTeachingInteractionMode
        from agents.cognition.teaching import (
            AdviceStore,
            apply_teaching_belief,
            empty_advice_store,
            record_teaching,
        )

        if self._teaching_mode is not CognitionTeachingInteractionMode.DETERMINISTIC:
            return competence, None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.declarative_advice
        owner = loop_input.agent_id
        advice = (
            carried
            if type(carried) is AdviceStore and carried.owner_id == owner
            else empty_advice_store(owner)
        )
        identity = None if snapshot is None else snapshot.social_identity
        relationships = () if snapshot is None else snapshot.relationships
        updated_advice = record_teaching(
            advice,
            loop_input.observation,
            relationships,
            self._teaching_policy,
            identity,
        )
        prior_ids = {row.occurrence_id for row in advice.rows}
        delta = tuple(
            row for row in updated_advice.rows if row.occurrence_id not in prior_ids
        )
        model = competence if competence is not None else empty_competence_model(owner)
        updated_model = apply_teaching_belief(
            model,
            delta,
            self._teaching_policy,
            relationships,
        )
        return cast("CompetenceSelfModel", updated_model), updated_advice

    def _prepare_world_model(
        self,
        loop_input: CognitiveLoopInput,
        emotional_evaluation: EmotionalStateEvaluation,
        memory: RetrievedMemoryContext,
    ) -> CausalWorldModel | None:
        from agents.cognition.configuration import CognitionWorldModelMode
        from agents.cognition.emotion import PassthroughEmotionalStateAppraiser
        from agents.cognition.world_model import (
            CausalWorldModel,
            empty_world_model,
            episodes_from_observation,
            episodes_from_reconstructions,
            update_world_model,
        )

        owner = loop_input.agent_id
        tick = loop_input.observation.tick
        mode = self._world_model_mode
        if mode is not CognitionWorldModelMode.ENABLED:
            _LOG.debug(
                "world_model_prepare owner_id=%s tick=%s mode=%s hypothesis_count=%s",
                owner.value,
                tick,
                mode.value,
                0,
            )
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.causal_world_model
        prior = (
            carried if type(carried) is CausalWorldModel else empty_world_model(owner)
        )
        policy = self._world_model_policy
        if policy is None:
            from agents.cognition.world_model import default_world_model_policy

            policy = default_world_model_policy(allow_provider=False)
        emotion = None
        if type(self._emotional_state) is not PassthroughEmotionalStateAppraiser:
            emotion = emotional_evaluation.state
        health = None
        body = loop_input.observation.self_body
        if body is not None:
            health = body.health.value
        observed = episodes_from_observation(loop_input.observation, owner, prior)
        recalled = episodes_from_reconstructions(
            memory,
            owner_id=owner,
            observer_id=loop_input.observation.observer_id,
            used_provenance_ids=tuple(episode.evidence_id for episode in observed),
        )
        episodes = observed + tuple(replace(episode, tick=tick) for episode in recalled)
        updated = update_world_model(
            prior,
            episodes,
            policy,
            tick=tick,
            observed_health=health,
            emotional_state=emotion,
        )
        _LOG.debug(
            "world_model_prepare owner_id=%s tick=%s mode=%s hypothesis_count=%s",
            owner.value,
            tick,
            mode.value,
            len(updated.hypotheses),
        )
        return updated

    def _effective_prospective_policy(
        self,
        budget_ledger: object | None,
        *,
        directive: object | None = None,
    ) -> object | None:
        from dataclasses import replace

        from agents.cognition.budget import BudgetDimension, TickBudgetLedger
        from agents.cognition.fidelity import CognitiveFidelityDirective
        from agents.cognition.prospective import ProspectivePolicy

        policy = self._prospective_policy
        if policy is None or type(policy) is not ProspectivePolicy:
            return policy
        fidelity = directive if type(directive) is CognitiveFidelityDirective else None
        if (
            fidelity is not None
            and not fidelity.uses_provider
            and not fidelity.expanded_pass_due
        ):
            return None
        effective = policy
        ledger = budget_ledger if type(budget_ledger) is TickBudgetLedger else None
        if ledger is not None:
            if ledger.check_timeout():
                effective = replace(
                    policy,
                    max_branches=1,
                    max_depth=1,
                    horizon=1,
                    max_llm_calls=0,
                    max_tokens=0,
                )
            else:
                branch_cap = ledger.effective_cap(
                    BudgetDimension.BRANCHES, policy.max_branches
                )
                depth_cap = ledger.effective_cap(
                    BudgetDimension.DEPTH, policy.max_depth
                )
                llm_cap = ledger.effective_cap(
                    BudgetDimension.LLM, policy.max_llm_calls
                )
                token_cap = ledger.effective_cap(
                    BudgetDimension.TOKENS, policy.max_tokens
                )
                depth = max(1, depth_cap) if depth_cap > 0 else 1
                branches = max(1, branch_cap) if branch_cap > 0 else 1
                effective = replace(
                    policy,
                    max_branches=branches,
                    max_depth=depth,
                    max_llm_calls=llm_cap,
                    max_tokens=token_cap,
                    horizon=min(policy.horizon, depth),
                )
        if fidelity is not None and not fidelity.uses_provider:
            fidelity_branch_cap = fidelity.prospective_branch_cap
            fidelity_depth_cap = fidelity.prospective_depth_cap
            assert fidelity_branch_cap is not None
            assert fidelity_depth_cap is not None
            depth = min(effective.max_depth, fidelity_depth_cap)
            effective = replace(
                effective,
                max_branches=min(effective.max_branches, fidelity_branch_cap),
                max_depth=depth,
                horizon=min(effective.horizon, depth),
                max_llm_calls=0,
                max_tokens=0,
            )
        if ledger is not None:
            ledger.note_planning_depth(effective.effective_depth)
        return effective

    def last_cognitive_budget_audit(self) -> object | None:
        """Side-channel audit from the latest prepare. Disabled returns none."""
        return self._last_cognitive_budget_audit

    def _prepare_theory_of_mind(
        self,
        loop_input: CognitiveLoopInput,
        emotional_evaluation: EmotionalStateEvaluation,
        memory: RetrievedMemoryContext,
        *,
        budget_ledger: object | None = None,
    ) -> TheoryOfMind | None:
        from agents.cognition.configuration import CognitionTheoryOfMindMode
        from agents.cognition.theory_of_mind import (
            TheoryOfMind,
            cues_from_observation,
            cues_from_reconstructions,
            default_theory_of_mind_policy,
            empty_theory_of_mind,
            update_theory_of_mind,
        )

        owner = loop_input.agent_id
        tick = loop_input.observation.tick
        mode = self._theory_of_mind_mode
        directive = loop_input.fidelity_directive
        if mode is not CognitionTheoryOfMindMode.ENABLED:
            _LOG.debug(
                "theory_of_mind_prepare owner_id=%s tick=%s mode=%s "
                "hypothesis_count=%s",
                owner.value,
                tick,
                mode.value,
                0,
            )
            _LOG.debug(
                "epistemic_prepare_skipped owner_id=%s tick=%s status=passthrough",
                owner.value,
                tick,
            )
            return None
        if directive is not None and directive.suppresses_theory_of_mind:
            _LOG.debug(
                "theory_of_mind_held owner_id=%s tick=%s fidelity=%s",
                owner.value,
                tick,
                directive.level.value,
            )
            return None
        snapshot = loop_input.snapshot
        carried = None if snapshot is None else snapshot.theory_of_mind
        prior = (
            carried if type(carried) is TheoryOfMind else empty_theory_of_mind(owner)
        )
        policy = self._theory_of_mind_policy
        if policy is None:
            policy = default_theory_of_mind_policy(allow_provider=False)
        intensity = None
        state = emotional_evaluation.state
        if state is not None:
            intensity = state.max_intensity()
        profiles = () if snapshot is None else snapshot.relationships
        observed = cues_from_observation(
            loop_input.observation,
            owner_id=owner,
            profiles=profiles,
            cue_cursor=prior.cue_cursor,
            owner_emotion_intensity=intensity,
            model=prior,
            policy=policy,
        )
        used = tuple(
            cue.evidence_id
            for cue in observed
            if cue.drop_code is None and cue.evidence_id
        )
        recalled = cues_from_reconstructions(
            memory,
            owner_id=owner,
            observer_id=loop_input.observation.observer_id,
            used_provenance_ids=used,
            policy=policy,
        )
        cues = observed + recalled
        max_new_subjects = None if directive is None else directive.max_new_tom_subjects
        if budget_ledger is not None or max_new_subjects is not None:
            from agents.cognition.budget import TickBudgetLedger

            ledger = budget_ledger if type(budget_ledger) is TickBudgetLedger else None
            allowed_subjects: set[object] = set()
            filtered = []
            for cue in cues:
                subject = getattr(cue, "subject_id", None)
                if subject is None:
                    filtered.append(cue)
                    continue
                if subject in allowed_subjects:
                    filtered.append(cue)
                    continue
                if (
                    max_new_subjects is not None
                    and len(allowed_subjects) >= max_new_subjects
                ):
                    continue
                if ledger is not None and not ledger.try_tom_target():
                    continue
                allowed_subjects.add(subject)
                filtered.append(cue)
            cues = tuple(filtered)
        updated = update_theory_of_mind(
            prior,
            cues,
            policy,
            owner_entity_id=loop_input.observation.observer_id,
        )
        _LOG.debug(
            "theory_of_mind_prepare owner_id=%s tick=%s mode=%s hypothesis_count=%s",
            owner.value,
            tick,
            mode.value,
            len(updated.hypotheses),
        )
        from agents.cognition.epistemic import (
            default_epistemic_policy,
            update_epistemic_state,
        )

        if directive is not None and not directive.refreshes_epistemic_attributions:
            _LOG.debug(
                "epistemic_prepare_held owner_id=%s tick=%s fidelity=%s",
                owner.value,
                tick,
                directive.level.value,
            )
            return updated
        epistemic = self._epistemic_policy
        if epistemic is None:
            epistemic = default_epistemic_policy()
        beliefs = memory.semantic_beliefs
        if not beliefs and snapshot is not None:
            beliefs = snapshot.semantic_beliefs
        if epistemic.max_depth == 0:
            _LOG.debug(
                "epistemic_prepare_skipped owner_id=%s tick=%s status=depth_zero",
                owner.value,
                tick,
            )
            return updated
        updated = update_epistemic_state(
            updated,
            loop_input.observation,
            beliefs,
            epistemic,
        )
        _LOG.debug(
            "epistemic_prepare owner_id=%s tick=%s mode=%s max_depth=%s "
            "attribution_count=%s",
            owner.value,
            tick,
            mode.value,
            epistemic.max_depth,
            len(updated.attributions),
        )
        return updated

    async def prepare(
        self,
        loop_input: CognitiveLoopInput,
        *,
        invocation_id: str,
        remembered_decisions: tuple[object, ...] = (),
    ) -> CognitiveLoopProposal:
        """Run perception through planning without memory updates or next state."""
        if type(loop_input) is not CognitiveLoopInput:
            raise TypeError("CognitiveLoop.prepare requires CognitiveLoopInput")
        if not isinstance(invocation_id, str) or not invocation_id.strip():
            raise ValueError("invocation_id must be a non-blank str")

        records: list[ComponentBoundaryRecord] = []
        agent_id = loop_input.agent_id.value
        directive = loop_input.fidelity_directive
        provider_enabled = directive is None or directive.uses_provider
        retrospective_enabled = (
            directive is None or directive.retrospective_counterfactuals_enabled
        )
        fail = self._make_fail(
            records=records, invocation_id=invocation_id, agent_id=agent_id
        )
        run_stage = self._make_run_stage(
            loop_input=loop_input,
            records=records,
            invocation_id=invocation_id,
            agent_id=agent_id,
            fail=fail,
        )

        from dataclasses import replace as _dc_replace

        from agents.cognition.budget import (
            BudgetGuardedProvider,
            TickBudgetLedger,
        )
        from agents.cognition.configuration import CognitionBudgetMode

        self._tick_budget_ledger = None
        self._last_cognitive_budget_audit = None
        budget_ledger: TickBudgetLedger | None = None
        provider = self._world_model_provider
        if (
            self._cognitive_budget_mode is CognitionBudgetMode.ENFORCED
            and self._cognitive_budget_policy is not None
        ):
            budget_ledger = TickBudgetLedger(
                owner_id=loop_input.agent_id,
                tick=loop_input.observation.tick,
                policy=self._cognitive_budget_policy,
            )
            self._tick_budget_ledger = budget_ledger
            if provider is not None:
                provider = BudgetGuardedProvider(inner=provider, ledger=budget_ledger)
        routed_provider = self._routed_task_provider
        if (
            routed_provider is not None
            and budget_ledger is not None
        ):
            routed_provider = BudgetGuardedProvider(
                inner=routed_provider, ledger=budget_ledger
            )
        social_provider = (
            routed_provider
            if routed_provider is not None
            and CognitiveModelTask.ROUTINE_SOCIAL in self._routed_tasks
            else provider
        )

        perception = await run_stage(
            kind=ComponentKind.PERCEPTION,
            ordinal=0,
            input_artifact=loop_input,
            awaitable=self._perception.interpret(loop_input),
            expected_type=InterpretedPerception,
        )
        memory = await run_stage(
            kind=ComponentKind.MEMORY_RETRIEVAL,
            ordinal=1,
            input_artifact=perception,
            awaitable=self._memory.retrieve(loop_input, perception),
            expected_type=RetrievedMemoryContext,
        )
        if budget_ledger is not None and memory.ranked_hits:
            keep = budget_ledger.truncate_memories(len(memory.ranked_hits))
            if keep < len(memory.ranked_hits):
                kept_hits = memory.ranked_hits[:keep]
                memory = _dc_replace(
                    memory,
                    ranked_hits=kept_hits,
                    memory_ids=tuple(hit.trace.memory_id for hit in kept_hits),
                )
        situation = await run_stage(
            kind=ComponentKind.SITUATION,
            ordinal=2,
            input_artifact=memory,
            awaitable=self._situation.model(loop_input, perception, memory),
            expected_type=SituationModel,
        )
        self_state = await run_stage(
            kind=ComponentKind.SELF_STATE,
            ordinal=3,
            input_artifact=situation,
            awaitable=self._self_state.project(loop_input, situation, memory),
            expected_type=SelfModel,
        )
        goal_board = await run_stage(
            kind=ComponentKind.GOAL_MANAGEMENT,
            ordinal=4,
            input_artifact=self_state,
            awaitable=self._goal_manager.manage(
                loop_input,
                situation,
                self_state,
                memory,
                **_accepted_keywords(
                    self._goal_manager.manage,
                    collective_projects_active=self._collective_projects_active,
                    public_goods_active=self._public_goods_active,
                ),
            ),
            expected_type=GoalBoard,
        )
        if retrospective_enabled:
            considered, skipped = self._consider(
                loop_input,
                remembered_decisions,
                memory=memory,
                goal_board=goal_board,
                self_model=self_state,
                budget_ledger=budget_ledger,
            )
            self._counterfactual_skipped = skipped
            self._last_counterfactual_scenarios = await self._rank_counterfactuals(
                loop_input,
                considered,
                provider=provider,
                budget_ledger=budget_ledger,
            )
            from agents.cognition.counterfactual import counterfactual_state_for

            self._counterfactual_state = counterfactual_state_for(
                self._last_counterfactual_scenarios  # type: ignore[arg-type]
            )
            self._counterfactual_suppressed = False
        else:
            self._counterfactual_skipped = 0
            self._counterfactual_fallback = False
            self._counterfactual_llm_calls = 0
            self._last_counterfactual_scenarios = ()
            self._counterfactual_suppressed = True
        prior_emotion = None
        if loop_input.snapshot is not None:
            prior_emotion = loop_input.snapshot.emotional_state
        emotional_evaluation = await run_stage(
            kind=ComponentKind.EMOTIONAL_STATE,
            ordinal=5,
            input_artifact=goal_board,
            awaitable=self._emotional_state.appraise(
                loop_input,
                perception,
                situation,
                memory,
                self_state,
                goal_board,
                prior_emotion,
                counterfactual_scenarios=self._last_counterfactual_scenarios,
            ),
            expected_type=EmotionalStateEvaluation,
        )
        world_model = self._prepare_world_model(
            loop_input, emotional_evaluation, memory
        )
        mind = self._prepare_theory_of_mind(
            loop_input,
            emotional_evaluation,
            memory,
            budget_ledger=budget_ledger,
        )
        reputation = self._prepare_reputation(loop_input)
        territorial_claims = self._prepare_territorial_claims(loop_input)
        group_formation = self._prepare_group_formation(loop_input)
        social_norms = self._prepare_social_norms(loop_input)
        possession_legitimacy = self._prepare_possession_legitimacy(loop_input)
        structured_commitments = self._prepare_structured_commitments(loop_input)
        (
            structured_commitments,
            reputation,
            social_norms,
        ) = self._fold_commitment_consequences(
            loop_input,
            structured_commitments,
            reputation,
            social_norms,
        )
        social_conventions = self._prepare_social_conventions(loop_input)
        artifact_interpretations = self._prepare_artifact_interpretations(loop_input)
        semantic_naming = self._prepare_semantic_naming(
            loop_input,
            group_formation=group_formation,
            social_norms=social_norms,
            social_conventions=social_conventions,
        )
        symbolic_language = self._prepare_symbolic_language(
            loop_input, semantic_naming=semantic_naming
        )
        cultural_narratives = self._prepare_cultural_narratives(
            loop_input,
            artifact_interpretations=artifact_interpretations,
            retrieve_context=memory,
        )
        competence = self._prepare_competence(loop_input, memory)
        competence, advice = self._prepare_teaching(loop_input, competence)
        advice_delta: tuple[object, ...] = ()
        if advice is not None:
            prior_advice = (
                None
                if loop_input.snapshot is None
                else loop_input.snapshot.declarative_advice
            )
            prior_ids = {
                getattr(row, "occurrence_id", None)
                for row in getattr(prior_advice, "rows", ())
            }
            advice_delta = tuple(
                row
                for row in getattr(advice, "rows", ())
                if getattr(row, "occurrence_id", None) not in prior_ids
            )
        developmental_knowledge = self._prepare_developmental_knowledge(
            loop_input, advice_delta=advice_delta
        )
        mentorship = self._prepare_mentorship(
            loop_input,
            advice_delta=advice_delta,
            semantic_naming=semantic_naming,
            social_conventions=social_conventions,
            cultural_narratives=cultural_narratives,
        )
        translation = self._prepare_translation(
            loop_input,
            semantic_naming=semantic_naming,
            symbolic_language=symbolic_language,
            advice_delta=advice_delta,
            mentorship=mentorship,
        )
        commons_candidate = None
        commons_formal_candidates: object | None = None
        commons_institution_candidates: object | None = None
        if self._commons_governance_enabled():
            from agents.cognition.commons_governance import (
                CommonsLedger,
                advance_commons_evidence,
                empty_commons_ledger,
            )
            from agents.cognition.commons_governance_actions import (
                select_commons_formal_rule_candidates,
                select_commons_institution_candidates,
            )

            assert self._commons_governance_stock_ids is not None
            commons_candidate = (
                getattr(loop_input.snapshot, "commons_governance_ledger", None)
                if loop_input.snapshot is not None
                else None
            )
            if type(commons_candidate) is not CommonsLedger:
                commons_candidate = self._commons_governance_ledger
            if type(commons_candidate) is not CommonsLedger:
                commons_candidate = empty_commons_ledger(
                    loop_input.agent_id,
                    loop_input.observation.observer_id,
                )
            commons_candidate = advance_commons_evidence(
                loop_input.agent_id,
                commons_candidate,
                loop_input.observation,
                self._commons_governance_stock_ids,
            )
            commons_formal_candidates = select_commons_formal_rule_candidates(
                commons_candidate,
                loop_input.observation.tick,
            )
            commons_institution_candidates = select_commons_institution_candidates(
                commons_candidate,
                loop_input.observation.tick,
            )
            _LOG.debug(
                "commons_governance_prepare reason_code=advanced count=%s",
                len(commons_candidate.transitions),
            )
        institution_concepts = self._prepare_institution_concepts(
            loop_input,
            social_norms=social_norms,
            social_conventions=social_conventions,
            group_formation=group_formation,
            possession_legitimacy=possession_legitimacy,
            advice_delta=advice_delta,
            mentorship=mentorship,
            commons_candidates=commons_institution_candidates,
        )
        office_concepts = self._prepare_office_concepts(
            loop_input,
            memory,
            norms=social_norms,
            conventions=social_conventions,
            institution_concepts=institution_concepts,
        )
        collective_decisions = self._prepare_collective_decisions(loop_input, memory)
        organization_concepts = self._prepare_organization_concepts(
            loop_input,
            institution_concepts=institution_concepts,
            offices=office_concepts,
            group_formation=group_formation,
            collective_decisions=collective_decisions,
            structured_commitments=structured_commitments,
            social_conventions=social_conventions,
        )
        organization_operations = self._prepare_organization_operations(
            loop_input,
            organization_concepts,
            office_concepts,
            collective_decisions,
            structured_commitments,
            possession_legitimacy,
        )
        market_institutions = self._prepare_market_institutions(
            loop_input,
            organization_concepts,
            office_concepts,
        )
        organization_agency = self._prepare_organization_agency(
            loop_input,
            organization_concepts,
        )
        formal_rules = self._prepare_formal_rules(
            loop_input,
            commons_candidates=commons_formal_candidates,
        )
        disputes = self._prepare_disputes(loop_input, memory)
        subjective_valuations, scarcity_beliefs, acceptance_memories = (
            self._prepare_subjective_valuations(
                loop_input,
                world_model=world_model,
                emotional_evaluation=emotional_evaluation,
            )
        )
        measurement_candidate = None
        if self._measurement_enabled:
            from agents.cognition.measurement import (
                MeasurementLedger,
                empty_measurement_ledger,
                ingest_measurement_observations,
            )
            from agents.cognition.measurement_communication import (
                ingest_measurement_communication,
            )

            measurement_candidate = (
                getattr(loop_input.snapshot, "measurement_ledger", None)
                if loop_input.snapshot is not None
                else None
            )
            if type(measurement_candidate) is not MeasurementLedger:
                measurement_candidate = self._measurement_ledger
            if measurement_candidate is None:
                measurement_candidate = empty_measurement_ledger(loop_input.agent_id)
            measurement_candidate = ingest_measurement_observations(
                cast(MeasurementLedger, measurement_candidate),
                loop_input.observation,
            )
            for communication in loop_input.observation.communications:
                measurement_candidate = ingest_measurement_communication(
                    measurement_candidate, communication
                )
        medical_candidate = None
        if self._medical_beliefs_enabled:
            from agents.cognition.medical_beliefs import (
                MedicalBeliefLedger,
            )
            from agents.cognition.medical_beliefs import (
                advance as advance_medical_beliefs,
            )

            medical_candidate = (
                getattr(loop_input.snapshot, "medical_belief_ledger", None)
                if loop_input.snapshot is not None
                else None
            )
            if type(medical_candidate) is not MedicalBeliefLedger:
                medical_candidate = self._medical_belief_ledger
            if type(medical_candidate) is not MedicalBeliefLedger:
                medical_candidate = MedicalBeliefLedger(
                    owner_id=loop_input.agent_id,
                    observer_entity_id=loop_input.observation.observer_id,
                )
            medical_candidate = advance_medical_beliefs(
                medical_candidate, loop_input.observation
            )
        from agents.cognition.measurement_actions import (
            measurement_evidence_candidates,
        )

        measurement_candidates = (
            ()
            if measurement_candidate is None
            else measurement_evidence_candidates(
                measurement_candidate, loop_input.observation
            )
        )
        accounting_ledger = self._prepare_accounting_ledgers(
            loop_input,
            structured_commitments=structured_commitments,
            subjective_valuations=subjective_valuations,
            organizations=organization_concepts,
        )
        from agents.cognition.accounting_ledgers import (
            accounting_evidence_candidates,
        )

        accounting_candidates = (
            ()
            if accounting_ledger is None
            else accounting_evidence_candidates(
                cast("Any", accounting_ledger),
                owner_id=loop_input.agent_id,
                tick=loop_input.observation.tick,
            )
        )
        evidence = self._prepare_evidence(
            loop_input,
            memory,
            accounting_candidates=accounting_candidates,
            measurement_candidates=measurement_candidates,
        )
        representation = self._prepare_representation(
            loop_input,
            organization_concepts=organization_concepts,
            offices=office_concepts,
            collective_decisions=collective_decisions,
            formal_rules=formal_rules,
        )
        diplomacy = self._prepare_diplomacy(
            loop_input,
            representation=representation,
            organization_concepts=organization_concepts,
            collective_decisions=collective_decisions,
            structured_commitments=structured_commitments,
            disputes=disputes,
            evidence=evidence,
        )
        organized_conflict = self._prepare_organized_conflict(
            loop_input,
            representation=representation,
            diplomacy=diplomacy,
        )
        borders = self._prepare_borders(
            loop_input,
            territorial_claims=territorial_claims,
            organization_concepts=organization_concepts,
            diplomacy=diplomacy,
        )
        migration_displacement = self._prepare_migration_displacement(
            loop_input,
            organization_concepts=organization_concepts,
            institution_concepts=institution_concepts,
            formal_rules=formal_rules,
            disputes=disputes,
            evidence=evidence,
            diplomacy=diplomacy,
            organized_conflict=organized_conflict,
            borders=borders,
        )
        mediation = self._prepare_mediation(loop_input, memory)
        mediation_authority = self._prepare_mediation_authority(
            loop_input,
            mediation,
            social_norms=social_norms,
            office_concepts=office_concepts,
            institution_concepts=institution_concepts,
        )
        institutional_memory = self._prepare_institutional_memory(
            loop_input,
            office_concepts=office_concepts,
            institution_concepts=institution_concepts,
            artifact_interpretations=artifact_interpretations,
            retrieved_memory_context=memory,
        )
        decision_audit: list[object] = []
        cultural_features = self._prepare_cultural_features(
            loop_input,
            advice_delta=advice_delta,
            semantic_naming=semantic_naming,
            social_conventions=social_conventions,
            cultural_narratives=cultural_narratives,
            social_norms=social_norms,
            artifact_interpretations=artifact_interpretations,
        )
        practical_knowledge = self._prepare_practical_knowledge(
            loop_input,
            advice_delta=advice_delta,
            artifact_interpretations=artifact_interpretations,
        )
        recipe_beliefs = self._prepare_recipe_beliefs(loop_input)
        production_recipe_id = None
        if (
            recipe_beliefs is not None
            and self._production_allow_provider
            and provider_enabled
        ):
            from agents.cognition.production_selection import select_production_recipe

            selection = await select_production_recipe(
                recipe_beliefs,
                allow_provider=True,
                provider=provider,
                tick=loop_input.observation.tick,
            )
            if selection.recipe_id is not None and not selection.fallback_used:
                production_recipe_id = selection.recipe_id
        competence_policy = self._competence_policy
        if (
            competence is not None
            and competence_policy is not None
            and competence_policy.allow_provider
            and provider_enabled
        ):
            from agents.cognition.competence_selection import select_competence_domains

            competence = await select_competence_domains(
                competence,
                competence_policy,
                provider=provider,
                tick=loop_input.observation.tick,
            )
        teaching_selection = None
        claim_policy = self._teaching_policy
        if (
            claim_policy is not None
            and claim_policy.allow_provider
            and competence is not None
            and provider_enabled
        ):
            from agents.cognition.teaching_selection import select_teaching_act

            chosen_act = await select_teaching_act(
                competence,
                claim_policy,
                provider=social_provider,
                tick=loop_input.observation.tick,
                observation=loop_input.observation,
            )
            if chosen_act is not None and not chosen_act.fallback_used:
                teaching_selection = (chosen_act.act, chosen_act.domain)
        policy = self._world_model_policy
        if (
            world_model is not None
            and policy is not None
            and policy.allow_provider
            and provider_enabled
        ):
            from agents.cognition.world_model_selection import (
                select_world_model_hypotheses,
            )

            world_model = await select_world_model_hypotheses(
                world_model,
                policy,
                provider=provider,
                tick=loop_input.observation.tick,
            )
        mind_policy = self._theory_of_mind_policy
        if (
            mind is not None
            and mind_policy is not None
            and mind_policy.allow_provider
            and provider_enabled
        ):
            from agents.cognition.theory_of_mind_selection import (
                select_theory_of_mind_hypotheses,
            )

            mind = await select_theory_of_mind_hypotheses(
                mind,
                mind_policy,
                provider=social_provider,
                tick=loop_input.observation.tick,
            )
        emergent_prices = self._prepare_emergent_prices(
            loop_input,
            subjective_valuations,
            acceptance_memories,
        )
        credit_relationships = self._prepare_credit_relationships(
            loop_input,
            structured_commitments,
            emergent_prices,
        )
        from agents.models import GoalId

        routine_directive = loop_input.routine_directive
        routine_focus_id = (
            goal_board.foci_ids[0] if len(goal_board.foci_ids) == 1 else None
        )
        routine_selected: RoutineCandidate | None = None
        if routine_directive is not None and routine_directive.shortcut_allowed:
            candidate = resolve_routine_candidate(
                routine_directive.state,
                loop_input.observation,
                goals=goal_board.goals,
                focus_id=routine_focus_id,
                recipe_beliefs=recipe_beliefs,
            )
            if candidate.reason is RoutineDecisionReason.SELECTED:
                escalation = screen_observation(
                    routine_directive.state,
                    loop_input.observation,
                    goals=goal_board.goals,
                    focus_id=routine_focus_id,
                    previous_focus_id=(
                        None
                        if routine_directive.previous_focus_id is None
                        else GoalId(routine_directive.previous_focus_id)
                    ),
                    foci_ids=goal_board.foci_ids,
                    reflection_due=routine_directive.reflection_due,
                    previous_result_signal=routine_directive.previous_result_signal,
                    key=candidate.key,
                )
                _LOG.debug(
                    "routine_shortcut_screened tick=%s reason_count=%s reasons=%s",
                    loop_input.observation.tick,
                    len(escalation.reasons),
                    ",".join(reason.value for reason in escalation.reasons),
                )
                if not escalation.vetoes:
                    routine_selected = candidate

        routine_shortcut = routine_selected is not None
        if routine_shortcut:
            assert routine_selected is not None
            shortcut_command = routine_selected.command
            shortcut_intent = routine_selected.intent
            assert shortcut_command is not None and shortcut_intent is not None
            shortcut_direction = (
                None
                if shortcut_intent.direction is None
                else ActionDirection(shortcut_intent.direction)
            )
            futures = PossibleFutures(loop_input.agent_id, (), 0.0)
            motivation = MotivationEvaluation(loop_input.agent_id, (), 0.0)
            intention = SelectedIntention(
                owner_id=loop_input.agent_id,
                intention=IntentionCode(shortcut_intent.label),
                source_motive=None,
                confidence=0.0,
                direction=shortcut_direction,
            )
            plan = ActionPlan(loop_input.agent_id, shortcut_command, 0.0)
            _LOG.debug(
                "routine_shortcut_selected tick=%s command_kind=%s",
                loop_input.observation.tick,
                shortcut_command.kind,
            )
        else:
            effective_prospective = self._effective_prospective_policy(
                budget_ledger, directive=directive
            )
            critical_eligible = _critical_prospective_eligible(
                loop_input.observation,
                routed_tasks=self._routed_tasks,
                routed_provider=routed_provider,
            )
            if critical_eligible:
                prospective_provider = routed_provider
            elif (
                routed_provider is not None
                and CognitiveModelTask.PLANNING in self._routed_tasks
            ):
                prospective_provider = routed_provider
            else:
                prospective_provider = provider
            futures = await run_stage(
                kind=ComponentKind.FUTURES,
                ordinal=6,
                input_artifact=emotional_evaluation,
                awaitable=self._futures.imagine(
                    loop_input,
                    situation,
                    self_state,
                    memory,
                    goal_board,
                    emotional_evaluation,
                    causal_world_model=world_model,
                    theory_of_mind=mind,
                    prospective_policy=effective_prospective,
                    llm_provider=prospective_provider,
                    budget_ledger=budget_ledger,
                    critical_eligible=critical_eligible,
                ),
                expected_type=PossibleFutures,
            )
            motivation = await run_stage(
                kind=ComponentKind.MOTIVATION,
                ordinal=7,
                input_artifact=futures,
                awaitable=self._motivation.evaluate(
                    loop_input,
                    situation,
                    self_state,
                    futures,
                    goal_board,
                    emotional_evaluation,
                    causal_world_model=world_model,
                    theory_of_mind=mind,
                ),
                expected_type=MotivationEvaluation,
            )
            norm_penalties = self._social_norm_penalties(
                loop_input, social_norms, futures
            )
            if norm_penalties is not None:
                social_norms = norm_penalties[0]
                norm_penalty_map = norm_penalties[1]
            else:
                norm_penalty_map = None
            convention_penalty_map = self._social_convention_penalties(
                loop_input, social_conventions, futures
            )
            artifact_penalty_map = self._artifact_inscribe_penalties(
                loop_input, futures
            )
            naming_penalty_map = self._naming_communicate_penalties(
                loop_input, semantic_naming, futures
            )
            narrative_penalty_map = self._narrative_communicate_penalties(
                loop_input, cultural_narratives, futures
            )
            intention = await run_stage(
                kind=ComponentKind.INTENTION,
                ordinal=8,
                input_artifact=motivation,
                awaitable=cast(
                    Callable[..., Awaitable[SelectedIntention]], self._intention.select
                )(
                    loop_input,
                    motivation,
                    futures,
                    goal_board,
                    emotional_evaluation,
                    self_state,
                    causal_world_model=world_model,
                    theory_of_mind=mind,
                    **_planner_options(
                        self._intention.select,
                        counterfactual_bias=self._counterfactual_bias(
                            loop_input, futures
                        ),
                        competence_policy=self._competence_policy,
                        competence_model=competence,
                        teaching_policy=self._teaching_policy,
                        territorial_claims=territorial_claims,
                        territorial_claim_mode=self._territorial_claim_mode,
                        social_norms=social_norms,
                        social_norm_mode=self._social_norm_mode,
                        norm_penalties=norm_penalty_map,
                        social_conventions=social_conventions,
                        social_convention_mode=self._social_convention_mode,
                        convention_penalties=convention_penalty_map,
                        artifact_interpretations=artifact_interpretations,
                        artifact_interpretation_mode=self._artifact_interpretation_mode,
                        artifact_penalties=artifact_penalty_map,
                        semantic_naming=semantic_naming,
                        semantic_naming_mode=self._semantic_naming_mode,
                        naming_penalties=naming_penalty_map,
                        cultural_narratives=cultural_narratives,
                        cultural_narrative_mode=self._cultural_narrative_mode,
                        narrative_penalties=narrative_penalty_map,
                        caregiving_cognition_mode=self._caregiving_cognition_mode,
                        care_action_policy=self._care_action_policy,
                        mentorship_spec=self._mentorship_spec,
                        cultural_features_spec=self._cultural_features_spec,
                        regional_migration_cognition_mode=(
                            self._regional_migration_cognition_mode
                        ),
                        regional_migration_hop_limit=self._regional_migration_hop_limit,
                        regional_memory=memory,
                        migration_displacement_bias=(
                            dict(self._prepared_migration_displacement_biases)
                            if migration_displacement is not None
                            and self._prepared_migration_displacement_biases
                            else None
                        ),
                        office_concepts=office_concepts,
                        office_succession_mode=self._office_succession_mode,
                        collective_decisions=collective_decisions,
                        collective_decision_mode=self._collective_decision_mode,
                        mediation=mediation,
                        mediation_authority=mediation_authority,
                        mediation_mode=self._mediation_mode,
                        decision_audit=decision_audit,
                    ),
                ),
                expected_type=SelectedIntention,
            )
            plan = await run_stage(
                kind=ComponentKind.PLANNING,
                ordinal=9,
                input_artifact=intention,
                awaitable=self._planner.plan(
                    loop_input,
                    intention,
                    futures,
                    memory,
                    goal_board,
                    emotional_evaluation,
                    **_planner_options(
                        self._planner.plan,
                        causal_world_model=world_model,
                        theory_of_mind=mind,
                        self_model=self_state,
                        strategy_mode=self._communication_strategy_mode,
                        strategy_policy=self._communication_strategy_policy,
                        reputation=reputation,
                        reputation_mode=self._reputation_mode,
                        reputation_policy=self._reputation_policy,
                        competence_model=competence,
                        teaching_mode=self._teaching_mode,
                        teaching_policy=self._teaching_policy,
                        teaching_selection=teaching_selection,
                        recipe_beliefs=recipe_beliefs,
                        selected_recipe_id=production_recipe_id,
                        supply_chains_active=self._supply_chains_active,
                        territorial_claims=territorial_claims,
                        territorial_claim_mode=self._territorial_claim_mode,
                        organized_conflict=self._prepared_organized_conflict,
                        organized_conflict_mode=self._organized_conflict_mode,
                        organized_conflict_policy=self._organized_conflict_policy,
                        social_norms=social_norms,
                        social_norm_mode=self._social_norm_mode,
                        social_conventions=social_conventions,
                        social_convention_mode=self._social_convention_mode,
                        artifact_interpretations=artifact_interpretations,
                        artifact_interpretation_mode=self._artifact_interpretation_mode,
                        durable_records_active=self._durable_records_active,
                        knowledge_repositories_active=self._knowledge_repositories_active,
                        possession_succession_active=self._possession_succession_active,
                        structured_commitments_active=self._structured_commitments_active,
                        commitment_horizon_ticks=self._commitment_horizon_ticks,
                        subjective_valuation_active=self._subjective_valuation_active,
                        subjective_valuation_max_bundle=self._subjective_valuation_max_bundle,
                        resource_exchange_profile_active=self._resource_exchange_profile_active,
                        collective_projects_active=self._collective_projects_active,
                        public_goods_active=self._public_goods_active,
                        semantic_naming=semantic_naming,
                        semantic_naming_mode=self._semantic_naming_mode,
                        symbolic_language=symbolic_language,
                        symbolic_language_mode=self._symbolic_language_mode,
                        translation=translation,
                        translation_mode=self._translation_mode,
                        institution_concepts=institution_concepts,
                        institution_concept_mode=self._institution_concept_mode,
                        office_concepts=office_concepts,
                        office_succession_mode=self._office_succession_mode,
                        collective_decisions=collective_decisions,
                        collective_decision_mode=self._collective_decision_mode,
                        mediation=mediation,
                        mediation_mode=self._mediation_mode,
                        institutional_memory=institutional_memory,
                        institutional_memory_mode=self._institutional_memory_mode,
                        institutional_teaching_enabled=(
                            self._teaching_mode is not None
                            and getattr(self._teaching_mode, "value", None)
                            == "deterministic"
                        ),
                        routed_provider=routed_provider,
                        institutional_selection_enabled=(
                            routed_provider is not None
                            and CognitiveModelTask.INSTITUTIONAL_REASONING
                            in self._routed_tasks
                        ),
                        cultural_narratives=cultural_narratives,
                        cultural_narrative_mode=self._cultural_narrative_mode,
                    ),
                ),
                expected_type=ActionPlan,
            )
        try:
            command = require_agent_command(plan.command)
        except TypeError:
            fail(
                reason=CognitionFailureReason.COMMAND_REJECTED,
                kind=ComponentKind.PLANNING,
                ordinal=9,
                input_artifact=intention,
            )
            raise  # pragma: no cover

        from agents.cognition.configuration import CognitionSymbolicLanguageMode

        if (
            self._symbolic_language_mode is CognitionSymbolicLanguageMode.DETERMINISTIC
            and symbolic_language is not None
        ):
            from agents.cognition.symbolic_language import symbolic_usage_update

            symbolic_language = symbolic_usage_update(
                symbolic_language,
                command,
                tick=loop_input.observation.tick,
                policy=self._symbolic_language_policy,
            )
        from agents.cognition.configuration import CognitionTranslationMode

        if (
            self._translation_mode is CognitionTranslationMode.DETERMINISTIC
            and translation is not None
        ):
            from agents.cognition.translation import translation_usage_update

            translation = translation_usage_update(
                translation,
                command,
                tick=loop_input.observation.tick,
                terminology=semantic_naming,
                mode=self._translation_mode,
                policy=self._translation_policy,
            )
        routine_attempt = None
        if routine_directive is not None and command == plan.command:
            routine_attempt = attempt_for_command(
                routine_directive.state,
                loop_input.observation,
                command,
                focus_id=routine_focus_id,
                intent=RoutineIntent(
                    intention.intention.value,
                    None if intention.direction is None else intention.direction.value,
                ),
                routine=routine_shortcut,
            )
        proposal = CognitiveLoopProposal(
            invocation_id=invocation_id,
            agent_id=loop_input.agent_id,
            loop_input=loop_input,
            perception=perception,
            memory=memory,
            situation=situation,
            self_state=self_state,
            goal_board=goal_board,
            emotional_state=emotional_evaluation,
            futures=futures,
            motivation=motivation,
            intention=intention,
            plan=plan,
            proposed_command=command,
            boundary_records=tuple(records),
            final_confidence=plan.confidence,
            routine_policy=routine_shortcut,
            routine_attempt=routine_attempt,
            causal_world_model=world_model,
            theory_of_mind=mind,
            reputation=reputation,
            territorial_claims=territorial_claims,
            group_formation=group_formation,
            social_norms=social_norms,
            possession_legitimacy=possession_legitimacy,
            structured_commitments=structured_commitments,
            subjective_valuations=subjective_valuations,
            scarcity_beliefs=scarcity_beliefs,
            acceptance_memories=acceptance_memories,
            social_conventions=social_conventions,
            artifact_interpretations=artifact_interpretations,
            semantic_naming=semantic_naming,
            symbolic_language=symbolic_language,
            translation=translation,
            institution_concepts=institution_concepts,
            office_concepts=office_concepts,
            organization_concepts=organization_concepts,
            organization_operations=organization_operations,
            market_institutions=market_institutions,
            emergent_prices=emergent_prices,
            credit_relationships=credit_relationships,
            accounting_ledger=accounting_ledger,
            organization_agency=organization_agency,
            formal_rules=formal_rules,
            disputes=disputes,
            evidence=evidence,
            representation=representation,
            diplomacy=diplomacy,
            organized_conflict=organized_conflict,
            borders=borders,
            migration_displacement=migration_displacement,
            collective_decisions=collective_decisions,
            collective_decision_audit=tuple(decision_audit),
            mediation=mediation,
            mediation_authority=mediation_authority,
            institutional_memory=institutional_memory,
            institutional_decay=self._prepared_institutional_decay,
            cultural_narratives=cultural_narratives,
            developmental_knowledge=developmental_knowledge,
            mentorship=mentorship,
            cultural_features=cultural_features,
            practical_knowledge=practical_knowledge,
            competence_model=competence,
            declarative_advice=advice,
            recipe_beliefs=recipe_beliefs,
            communication_intent=plan.communication_intent,
            communication_intent_audit=plan.communication_intent_audit,
            medical_belief_ledger=medical_candidate,
            commons_governance_ledger=commons_candidate,
        )
        if type(budget_ledger) is TickBudgetLedger:
            self._last_cognitive_budget_audit = budget_ledger.snapshot()
        _LOG.debug(
            "cognitive_loop_prepared",
            extra={
                "cognition": {
                    "invocation_id": invocation_id,
                    "agent_id": agent_id,
                    "boundary_count": len(records),
                    "final_confidence": plan.confidence,
                    "command_type": type(command).__name__,
                    "goal_count": len(goal_board.goals),
                    "status": "prepared",
                }
            },
        )
        return proposal

    def _prepare_institutional_memory(
        self,
        loop_input: CognitiveLoopInput,
        *,
        office_concepts: object | None,
        institution_concepts: object | None,
        artifact_interpretations: object | None,
        retrieved_memory_context: object | None,
    ) -> object | None:
        from agents.cognition.configuration import (
            CognitionInstitutionalMemoryMode,
        )

        if (
            self._institutional_memory_mode
            is not CognitionInstitutionalMemoryMode.DETERMINISTIC
        ):
            return None
        snapshot = loop_input.snapshot
        carried = (
            None
            if snapshot is None
            else getattr(snapshot, "institutional_memory", None)
        )
        identity = None if snapshot is None else snapshot.social_identity
        if identity is None:
            return carried
        from agents.cognition.institution_concepts import InstitutionConceptLedger
        from agents.cognition.institutional_memory import (
            InstitutionalMemoryLedger,
            apply_institutional_memory_update,
        )
        from agents.cognition.offices import OfficeConceptLedger

        if carried is not None and type(carried) is not InstitutionalMemoryLedger:
            return None
        return apply_institutional_memory_update(
            owner_id=loop_input.agent_id,
            observation=loop_input.observation,
            identity=identity,
            previous=carried,
            office_concepts=(
                office_concepts
                if isinstance(office_concepts, OfficeConceptLedger)
                else None
            ),
            institution_concepts=(
                institution_concepts
                if isinstance(institution_concepts, InstitutionConceptLedger)
                else None
            ),
            artifact_interpretations=(
                artifact_interpretations
                if type(artifact_interpretations).__name__
                == "ArtifactInterpretationLedger"
                else None
            ),
            retrieved_memory_context=retrieved_memory_context,
            teaching_enabled=(
                self._teaching_mode is not None
                and getattr(self._teaching_mode, "value", None) == "deterministic"
            ),
        )

    async def complete(
        self,
        proposal: CognitiveLoopProposal,
        *,
        effective_command: AgentCommand,
        reflection_cursor: object | None = None,
        decision_journal: tuple[object, ...] | None = None,
        command_override: bool = False,
    ) -> CognitiveLoopResult:
        """Bind the effective command and complete memory-update / next state.

        ``effective_command`` may differ from ``proposal.proposed_command`` after
        trusted intervention. Memory hooks and ``last_command_kind`` always use
        the effective command, never a suppressed proposal.
        """
        if type(proposal) is not CognitiveLoopProposal:
            raise TypeError("complete requires CognitiveLoopProposal")
        command = require_agent_command(effective_command)
        records = list(proposal.boundary_records)
        loop_input = proposal.loop_input
        experiment_candidate = None
        replication_candidate = None
        snapshot = getattr(loop_input, "snapshot", None)
        if self._bounded_experimentation_caps is not None:
            from agents.cognition.experimentation import (
                ExperimentLedger,
                empty_experiment_ledger,
            )
            from agents.cognition.replication import (
                ReplicationLedger,
                empty_replication_ledger,
            )

            experiment_candidate = (
                getattr(snapshot, "experiment_ledger", None)
                if snapshot is not None
                else None
            )
            if type(experiment_candidate) is not ExperimentLedger:
                experiment_candidate = self._experiment_ledger
            if experiment_candidate is None:
                experiment_candidate = empty_experiment_ledger(
                    proposal.agent_id, self._bounded_experimentation_caps
                )
            replication_candidate = (
                getattr(snapshot, "replication_ledger", None)
                if snapshot is not None
                else None
            )
            if type(replication_candidate) is not ReplicationLedger:
                replication_candidate = self._replication_ledger
            if replication_candidate is None:
                replication_candidate = empty_replication_ledger(proposal.agent_id)
        measurement_candidate = None
        if self._measurement_enabled:
            from agents.cognition.measurement import (
                MeasurementLedger,
                empty_measurement_ledger,
                ingest_measurement_observations,
            )
            from agents.cognition.measurement_communication import (
                ingest_measurement_communication,
            )

            measurement_candidate = (
                getattr(snapshot, "measurement_ledger", None)
                if snapshot is not None
                else None
            )
            if type(measurement_candidate) is not MeasurementLedger:
                measurement_candidate = self._measurement_ledger
            if measurement_candidate is None:
                measurement_candidate = empty_measurement_ledger(proposal.agent_id)
            measurement_candidate = ingest_measurement_observations(
                cast(MeasurementLedger, measurement_candidate),
                loop_input.observation,
            )
            for communication in loop_input.observation.communications:
                measurement_candidate = ingest_measurement_communication(
                    measurement_candidate, communication
                )
        scientific_model_candidate = None
        if self._scientific_model_enabled and experiment_candidate is not None:
            from agents.cognition.scientific_model_lifecycle import (
                advance_scientific_models,
            )
            from agents.cognition.scientific_models import (
                ScientificModelLedger,
                empty_scientific_model_ledger,
            )

            scientific_model_candidate = (
                getattr(snapshot, "scientific_model_ledger", None)
                if snapshot is not None
                else None
            )
            if type(scientific_model_candidate) is not ScientificModelLedger:
                scientific_model_candidate = self._scientific_model_ledger
            if scientific_model_candidate is None:
                scientific_model_candidate = empty_scientific_model_ledger(
                    proposal.agent_id
                )
            assert type(scientific_model_candidate) is ScientificModelLedger
            previous_scientific_models = scientific_model_candidate
            scientific_model_candidate = advance_scientific_models(
                scientific_model_candidate,
                loop_input.observation,
                experiment_ledger=experiment_candidate,
            )
        else:
            previous_scientific_models = None
        competing_theory_candidate = None
        if self._competing_theory_enabled and scientific_model_candidate is not None:
            from agents.cognition.competing_theories import (
                CompetingTheoryLedger,
                empty_competing_theory_ledger,
            )
            from agents.cognition.competing_theory_policy import (
                advance_competing_theories,
            )

            competing_theory_candidate = (
                getattr(snapshot, "competing_theory_ledger", None)
                if snapshot is not None
                else None
            )
            if type(competing_theory_candidate) is not CompetingTheoryLedger:
                competing_theory_candidate = self._competing_theory_ledger
            if competing_theory_candidate is None:
                competing_theory_candidate = empty_competing_theory_ledger(
                    proposal.agent_id
                )
            assert type(competing_theory_candidate) is CompetingTheoryLedger
            competing_theory_candidate = advance_competing_theories(
                competing_theory_candidate,
                loop_input.observation,
                previous_scientific_models=previous_scientific_models,
                scientific_models=scientific_model_candidate,
            )
        protected_replication_ids: frozenset[str] = frozenset()
        if replication_candidate is not None:
            from agents.cognition.replication_actions import (
                protected_replication_hypothesis_ids,
            )
            from agents.cognition.replication_communication import (
                ingest_replication_communication,
            )
            from agents.cognition.replication_interpretation import (
                ReplicationOwnerContext,
            )
            from social.relationships import RelationshipDimension

            protected_replication_ids = protected_replication_hypothesis_ids(
                replication_candidate
            )
            trust_entries: list[tuple[str, float | None]] = []
            for profile in (
                getattr(snapshot, "relationships", ()) if snapshot is not None else ()
            ):
                for dimension in getattr(profile, "dimensions", ()):
                    if dimension.dimension is RelationshipDimension.TRUST:
                        trust_entries.append(
                            (
                                profile.target_id.value,
                                max(
                                    0.0,
                                    min(
                                        1.0,
                                        (float(dimension.value) + 1.0) / 2.0,
                                    ),
                                ),
                            )
                        )
            replication_candidate, _ = ingest_replication_communication(
                proposal.agent_id,
                replication_candidate,
                loop_input.observation,
                ReplicationOwnerContext(trust_by_entity=tuple(trust_entries)),
            )
            from agents.cognition.replication_communication import (
                observe_replication_delivery,
            )

            replication_candidate, _observed_sends = observe_replication_delivery(
                replication_candidate, loop_input.observation
            )
            replication_context = ReplicationOwnerContext(
                trust_by_entity=tuple(trust_entries)
            )
        else:
            replication_context = None
        agent_id = loop_input.agent_id.value
        invocation_id = proposal.invocation_id
        fail = self._make_fail(
            records=records, invocation_id=invocation_id, agent_id=agent_id
        )
        run_stage = self._make_run_stage(
            loop_input=loop_input,
            records=records,
            invocation_id=invocation_id,
            agent_id=agent_id,
            fail=fail,
        )

        effective_plan = ActionPlan(
            owner_id=proposal.plan.owner_id,
            command=command,
            confidence=proposal.plan.confidence,
            decision_metadata=proposal.plan.decision_metadata,
            communication_intent=proposal.plan.communication_intent,
            communication_intent_audit=proposal.plan.communication_intent_audit,
        )
        updates = await run_stage(
            kind=ComponentKind.MEMORY_UPDATE,
            ordinal=10,
            input_artifact=effective_plan,
            awaitable=self._memory_updates.propose_updates(
                loop_input,
                effective_plan,
                proposal.perception,
                proposal.memory,
                proposal.intention,
                proposal.self_state,
            ),
            expected_type=tuple,
        )
        assert type(updates) is tuple
        experiment_candidate = self._remember_experiments(
            loop_input, experiment_candidate
        )
        experiment_candidate = self._ingest_scientific_hypotheses(
            loop_input,
            experiment_candidate,
            protected_hypothesis_ids=protected_replication_ids,
        )
        if replication_candidate is not None and experiment_candidate is not None:
            from agents.cognition.replication_actions import (
                correlate_replication_occurrences,
            )

            replication_candidate, experiment_candidate = (
                correlate_replication_occurrences(
                    proposal.agent_id,
                    replication_candidate,
                    experiment_candidate,
                    loop_input.observation,
                )
            )
        updates = self._annotate_claim_violations(proposal, updates)
        updates = self._append_norm_trust(proposal, updates)
        updates = self._append_commitment_memory(proposal, updates)
        updates = self._append_commitment_relationships(proposal, updates)
        consolidation = await self._plan_sleep_consolidation(
            proposal=proposal,
            command=command,
            updates=updates,
        )
        reflection = await self._plan_reflection(
            proposal=proposal,
            updates=updates,
            consolidation=consolidation,
            reflection_cursor=reflection_cursor,
            decision_journal=decision_journal,
        )
        identity_revisions, identity_dissonance = self._identity_revisions(
            proposal=proposal,
            updates=updates,
            consolidation=consolidation,
            reflection=reflection,
            command=command,
        )
        updates, identity_revisions = self._merge_counterfactual_conclusions(
            proposal=proposal,
            updates=updates,
            identity_revisions=identity_revisions,
        )
        updates = self._merge_narrative_belief_uplift(
            proposal=proposal,
            updates=updates,
        )

        next_state = InternalAgentState(
            owner_id=loop_input.agent_id,
            invocation_count=loop_input.internal_state.invocation_count + 1,
            last_intention=(
                proposal.intention.intention
                if type(proposal.intention.intention) is IntentionCode
                else None
            ),
            last_command_kind=type(command).__name__.lower(),
        )
        pending_accesses = proposal.memory.pending_accesses
        if consolidation is not None:
            from memory.models import MemoryAccessReceipt

            assert proposal.loop_input.snapshot is not None
            stored_ids = {
                trace.memory_id for trace in proposal.loop_input.snapshot.memories
            }
            pending_accesses = pending_accesses + tuple(
                MemoryAccessReceipt(
                    memory_id=memory_id,
                    access_tick=consolidation.audit.tick,
                    operation_id=(
                        f"offline-consolidation:{consolidation.audit.tick}:"
                        f"{memory_id.value}"
                    ),
                )
                for memory_id in consolidation.selection.strengthen_ids
                if memory_id in stored_ids
            )
        collective_decisions = proposal.collective_decisions
        if proposal.collective_decision_audit:
            from agents.cognition.collective_decision_actions import (
                collective_decision_command_direction,
            )
            from agents.cognition.collective_decisions import (
                CollectiveDecisionBiasAudit,
                CollectiveDecisionLedger,
                append_collective_decision_influence,
            )

            if type(collective_decisions) is CollectiveDecisionLedger:
                final_direction = collective_decision_command_direction(command)
                for audit in proposal.collective_decision_audit:
                    if type(audit) is not CollectiveDecisionBiasAudit:
                        continue
                    collective_decisions = append_collective_decision_influence(
                        collective_decisions,
                        audit=audit,
                        final_direction=final_direction,
                        tick=loop_input.observation.tick,
                        policy=self._collective_decision_policy,
                    )
        mediation = proposal.mediation
        from agents.cognition.configuration import CognitionMediationMode
        from agents.cognition.mediation import MediationLedger

        if (
            self._mediation_mode is CognitionMediationMode.DETERMINISTIC
            and type(mediation) is MediationLedger
        ):
            from agents.cognition.mediation_actions import (
                record_mediation_attempt,
                selected_mediation_recommendation,
            )

            recommendation = selected_mediation_recommendation(
                mediation, loop_input.agent_id, loop_input.observation.tick
            )
            if recommendation is not None and type(command) is Give:
                snapshot = loop_input.snapshot
                identity = None if snapshot is None else snapshot.social_identity
                mediation = record_mediation_attempt(
                    mediation,
                    recommendation,
                    owner_id=loop_input.agent_id,
                    tick=loop_input.observation.tick,
                    final_command=command,
                    identity=identity,
                )
        from agents.cognition.configuration import (
            CognitionInstitutionalMemoryMode,
        )
        from agents.cognition.institutional_memory import (
            InstitutionalMemoryLedger,
            InstitutionalMemorySelection,
        )

        institutional_memory = proposal.institutional_memory
        selection = proposal.plan.institutional_memory_selection
        if selection is not None:
            if (
                self._institutional_memory_mode
                is not CognitionInstitutionalMemoryMode.DETERMINISTIC
            ):
                raise ValueError("institutional_memory_selection for disabled owner")
            if type(selection) is not InstitutionalMemorySelection:
                raise TypeError(
                    "institutional_memory_selection must be "
                    "InstitutionalMemorySelection"
                )
            if type(institutional_memory) is not InstitutionalMemoryLedger:
                raise TypeError("institutional_memory ledger missing")
            from agents.cognition.institutional_memory_actions import (
                complete_institutional_memory_use,
            )

            institutional_memory = complete_institutional_memory_use(
                institutional_memory,
                selection,
                owner_id=loop_input.agent_id,
                invocation_id=invocation_id,
                final_command=command,
                tick=loop_input.observation.tick,
            )
        disputes = proposal.disputes
        from agents.cognition.configuration import CognitionDisputeMode
        from agents.cognition.legal_disputes import (
            DisputeLedger,
            record_dispute_utterance,
        )

        if self._dispute_mode is CognitionDisputeMode.DETERMINISTIC and (
            type(disputes) is DisputeLedger
        ):
            snapshot = loop_input.snapshot
            disputes = record_dispute_utterance(
                disputes,
                owner_id=loop_input.agent_id,
                tick=loop_input.observation.tick,
                command=command,
                identity=(None if snapshot is None else snapshot.social_identity),
                policy=self._dispute_policy,
            )
        evidence = proposal.evidence
        from agents.cognition.configuration import CognitionEvidenceMode
        from agents.cognition.evidence_testimony import (
            EvidenceLedger,
            record_evidence_utterance,
        )

        if self._evidence_mode is CognitionEvidenceMode.DETERMINISTIC and (
            type(evidence) is EvidenceLedger
        ):
            evidence = record_evidence_utterance(
                evidence,
                command,
                owner_id=loop_input.agent_id,
                tick=loop_input.observation.tick,
            )
        representation = proposal.representation
        from agents.cognition.configuration import CognitionRepresentationMode
        from agents.cognition.delegation_representation import (
            RepresentationLedger,
            record_representation_utterance,
        )

        if (
            self._representation_mode is CognitionRepresentationMode.DETERMINISTIC
            and type(representation) is RepresentationLedger
        ):
            representation = record_representation_utterance(
                representation,
                command,
                owner_id=loop_input.agent_id,
                tick=loop_input.observation.tick,
                organization_concepts=proposal.organization_concepts,
                collective_decisions=proposal.collective_decisions,
                offices=proposal.office_concepts,
                formal_rules=proposal.formal_rules,
                policy=self._representation_policy,
            )
        from agents.cognition.configuration import CognitionDiplomacyMode
        from agents.cognition.diplomacy import (
            DiplomacyLedger,
            record_diplomacy_utterance,
        )

        diplomacy = proposal.diplomacy
        if (
            self._diplomacy_mode is CognitionDiplomacyMode.DETERMINISTIC
            and type(diplomacy) is DiplomacyLedger
        ):
            diplomacy = record_diplomacy_utterance(
                diplomacy,
                command,
                owner_id=loop_input.agent_id,
                tick=loop_input.observation.tick,
                representation=representation,
                organization_concepts=proposal.organization_concepts,
                collective_decisions=proposal.collective_decisions,
                structured_commitments=proposal.structured_commitments,
                disputes=proposal.disputes,
                evidence=proposal.evidence,
                policy=self._diplomacy_policy,
            )
        from agents.cognition.configuration import CognitionOrganizedConflictMode
        from agents.cognition.organized_conflict import (
            ConflictLedger,
            OrganizedConflictPolicy,
            record_organized_conflict_utterance,
        )

        if (
            self._organized_conflict_mode
            is CognitionOrganizedConflictMode.DETERMINISTIC
            and type(proposal.organized_conflict) is ConflictLedger
            and type(self._organized_conflict_policy) is OrganizedConflictPolicy
        ):
            proposal = replace(
                proposal,
                organized_conflict=record_organized_conflict_utterance(
                    proposal.organized_conflict,
                    command,
                    owner_id=loop_input.agent_id,
                    tick=loop_input.observation.tick,
                    policy=self._organized_conflict_policy,
                ),
            )
        from agents.cognition.configuration import (
            CognitionScientificHypothesesMode,
        )

        if (
            self._scientific_hypotheses_mode
            is CognitionScientificHypothesesMode.DETERMINISTIC
            and type(command) is Wait
        ):
            if replication_candidate is not None and experiment_candidate is not None:
                from agents.cognition.replication_actions import (
                    compile_replication_test,
                )

                compiled_replication = compile_replication_test(
                    loop_input.agent_id,
                    replication_candidate,
                    experiment_candidate,
                    loop_input.observation,
                    source_context=replication_context,
                )
                replication_candidate = compiled_replication.replication_ledger
                experiment_candidate = compiled_replication.experiment_ledger
                if compiled_replication.attempt_token is not None:
                    protected_replication_ids = frozenset(
                        {
                            *protected_replication_ids,
                            *(
                                row.hypothesis_id
                                for row in replication_candidate.attempts
                                if row.attempt_token
                                == compiled_replication.attempt_token
                            ),
                        }
                    )
                if compiled_replication.command is not None:
                    command = cast(AgentCommand, compiled_replication.command)
            if type(command) is Wait and experiment_candidate is not None:
                from agents.cognition.experimentation import (
                    compile_scientific_test,
                )

                compiled = compile_scientific_test(
                    loop_input.agent_id,
                    experiment_candidate,
                    loop_input.observation,
                    formulate_if_missing=True,
                    causal_model=proposal.causal_world_model,
                    excluded_hypothesis_ids=protected_replication_ids,
                    protected_hypothesis_ids=protected_replication_ids,
                )
                experiment_candidate = compiled.ledger
                if compiled.command is not None:
                    command = compiled.command
        if (
            type(command) is Wait
            and self._measurement_enabled
            and measurement_candidate is not None
        ):
            from agents.cognition.measurement_actions import (
                compile_measurement_action,
            )

            compiled_measurement = compile_measurement_action(
                loop_input.observation,
                measurement_candidate,
                tick=loop_input.observation.tick,
            )
            if compiled_measurement is not None:
                command = cast(AgentCommand, compiled_measurement)
        if (
            type(command) is Experiment
            and replication_candidate is not None
            and experiment_candidate is not None
        ):
            from agents.cognition.experimentation import HypothesisSourceKind
            from agents.cognition.replication_designs import (
                source_draft_for_hypothesis,
            )

            hypothesis_id = getattr(command, "hypothesis_id", "")
            hypothesis = next(
                (
                    row
                    for row in experiment_candidate.hypotheses
                    if row.hypothesis_id == hypothesis_id
                ),
                None,
            )
            if hypothesis is None:
                hypothesis = next(
                    (
                        row
                        for row in experiment_candidate.hypotheses
                        if row.active
                        and row.operator is getattr(command, "operator", None)
                        and row.operand_a_id
                        == getattr(
                            getattr(command, "operand_a_id", None),
                            "value",
                            "",
                        )
                    ),
                    None,
                )
            if (
                hypothesis is not None
                and hypothesis.source_kind is not HypothesisSourceKind.COMMUNICATED
                and not any(
                    row.hypothesis_id == hypothesis_id
                    for row in replication_candidate.attempts
                )
                and not any(
                    row.hypothesis_id == hypothesis_id
                    for row in replication_candidate.source_drafts
                )
            ):
                draft = source_draft_for_hypothesis(
                    proposal.agent_id,
                    hypothesis,
                    loop_input.observation,
                )
                if draft is not None:
                    replication_candidate = replace(
                        replication_candidate,
                        source_drafts=(
                            *replication_candidate.source_drafts,
                            draft,
                        ),
                    )
        if (
            self._scientific_hypotheses_mode
            is CognitionScientificHypothesesMode.DETERMINISTIC
            and type(command) in (Talk, Tell)
            and self._bounded_experimentation_caps is not None
        ):
            ledger = experiment_candidate
            if ledger is not None:
                from agents.cognition.scientific_hypothesis_communication import (
                    attach_scientific_hypothesis_claim,
                )

                selected = self._select_scientific_hypothesis(
                    ledger, loop_input.observation.tick
                )
                if selected is not None:
                    command = cast(
                        AgentCommand,
                        attach_scientific_hypothesis_claim(command, selected),
                    )
        if replication_candidate is not None and type(command) in (Talk, Tell):
            from agents.cognition.replication_communication import (
                attach_replication_message,
                select_replication_speech,
            )

            replication_candidate, replication_document = select_replication_speech(
                replication_candidate, loop_input.observation, command
            )
            if replication_document is not None:
                command = cast(
                    AgentCommand,
                    attach_replication_message(command, replication_document),
                )
        if measurement_candidate is not None and type(command) in (Talk, Tell):
            from agents.cognition.measurement_communication import (
                attach_measurement_report,
                select_measurement_report,
            )

            measurement_report = select_measurement_report(measurement_candidate)
            if measurement_report is not None:
                command = cast(
                    AgentCommand,
                    attach_measurement_report(command, measurement_report),
                )
        if competing_theory_candidate is not None and type(command) in (Talk, Tell):
            from agents.cognition.competing_theory_communication import (
                attach_theory_message,
            )
            from agents.cognition.competing_theory_policy import (
                record_theory_outbound,
                select_theory_speech,
            )

            announcement_ledger = self._competing_theory_ledger
            if announcement_ledger is None and snapshot is not None:
                announcement_ledger = getattr(snapshot, "competing_theory_ledger", None)
            if announcement_ledger is not None:
                recipient_id = getattr(command, "recipient_id", None)
                selected_theory = select_theory_speech(
                    cast(Any, announcement_ledger),
                    command,
                    recipient_entity_id=(
                        None
                        if recipient_id is None
                        else str(getattr(recipient_id, "value", recipient_id))
                    ),
                )
                if selected_theory is not None:
                    theory_message, theory_stance = selected_theory
                    attached_command = attach_theory_message(command, theory_message)
                    if attached_command is not command:
                        command = cast(AgentCommand, attached_command)
                        competing_theory_candidate = record_theory_outbound(
                            competing_theory_candidate,
                            recipient_entity_id=str(
                                getattr(recipient_id, "value", recipient_id)
                            ),
                            stance=theory_stance,
                            act=theory_message.act,
                            frame_digest=theory_message.frame_digest,
                            send_tick=loop_input.observation.tick,
                        )
        if type(command_override) is not bool:
            raise TypeError("command_override must be bool")
        medical_candidate = None
        if self._medical_beliefs_enabled:
            from agents.cognition.medical_beliefs import (
                MedicalBeliefLedger,
                recent_outbound_proposal,
                record_outbound_proposal,
            )

            raw_medical = proposal.medical_belief_ledger
            if type(raw_medical) is MedicalBeliefLedger:
                medical_candidate = raw_medical
        if medical_candidate is not None and not command_override:
            from agents.cognition.medical_beliefs_actions import (
                select_medical_intervention,
            )
            from agents.cognition.medical_beliefs_communication import (
                attach_medical_belief_message,
                build_medical_belief_talk,
                select_medical_belief_message,
                select_medical_recipient,
            )

            tick = loop_input.observation.tick
            message = select_medical_belief_message(medical_candidate, tick=tick)
            medical_command: AgentCommand | None = None
            recipient_entity_id = None
            if message is not None and isinstance(command, (Talk, Tell)):
                attached_medical = attach_medical_belief_message(command, message)
                if attached_medical is not command:
                    medical_command = cast(AgentCommand, attached_medical)
                    recipient_entity_id = command.recipient_id
            elif message is not None and type(command) is Wait and tick % 4 == 0:
                peer = select_medical_recipient(loop_input.observation)
                if peer is not None:
                    talk = build_medical_belief_talk(
                        loop_input.observation,
                        medical_candidate,
                        tick=tick,
                        recipient_id=peer,
                        message=message,
                    )
                    if talk is not None:
                        medical_command = talk
                        recipient_entity_id = peer
            if (
                medical_command is not None
                and recipient_entity_id is not None
                and message is not None
                and not recent_outbound_proposal(
                    medical_candidate,
                    tick=tick,
                    recipient_entity_id=recipient_entity_id,
                    root=message.root,
                    outlook=message.outlook,
                )
            ):
                command = medical_command
                medical_candidate = record_outbound_proposal(
                    medical_candidate,
                    tick=tick,
                    recipient_entity_id=recipient_entity_id,
                    root=message.root,
                    outlook=message.outlook,
                )
            elif type(command) is Wait:
                intervention = select_medical_intervention(
                    loop_input.observation,
                    medical_candidate,
                    tick=tick,
                )
                if intervention is not None:
                    command = cast(AgentCommand, intervention.command)
                    from agents.cognition.medical_beliefs import (
                        begin_attempt,
                    )

                    medical_candidate = begin_attempt(
                        medical_candidate,
                        tick=tick,
                        cause=intervention.cause,
                        practice=intervention.practice,
                    )
        commons_candidate = None
        if self._commons_governance_enabled():
            from agents.cognition.commons_governance import CommonsLedger

            raw_commons = proposal.commons_governance_ledger
            if type(raw_commons) is CommonsLedger:
                commons_candidate = raw_commons
        if commons_candidate is not None and not command_override:
            from agents.cognition.commons_governance_actions import (
                decorate_commons_speech,
                maybe_defer_commons_drink,
                normalized_thirst,
            )

            thirst = normalized_thirst(loop_input.observation)
            deferral = maybe_defer_commons_drink(
                commons_candidate,
                loop_input.observation,
                command,
            )
            command = deferral.command
            commons_candidate = deferral.ledger
            command, commons_candidate = decorate_commons_speech(
                commons_candidate,
                loop_input.observation,
                command,
                deferred_draw=deferral.deferred,
                thirst=thirst,
            )
            _LOG.debug(
                "commons_governance_complete reason_code=%s count=1",
                "deferred" if deferral.deferred else "adapted",
            )
        elif commons_candidate is not None and command_override:
            _LOG.debug(
                "commons_governance_complete reason_code=override_suppressed count=1"
            )
        local_pressure_hypotheses = None
        if self._overexploitation_inference_enabled:
            from agents.cognition.overexploitation_inference import (
                infer_local_extraction_pressure,
            )

            local_pressure_hypotheses = infer_local_extraction_pressure(
                loop_input.agent_id,
                loop_input.observation,
            )
        result = CognitiveLoopResult(
            invocation_id=invocation_id,
            agent_id=loop_input.agent_id,
            command=command,
            boundary_records=tuple(records),
            memory_update_intents=cast(tuple[MemoryUpdateIntent, ...], updates),
            final_confidence=proposal.final_confidence,
            internal_state=next_state,
            pending_accesses=pending_accesses,
            pending_reconsolidation=proposal.memory.reconsolidation,
            pending_semanticization=proposal.memory.pending_semanticization,
            offline_consolidation=consolidation,
            reflection=reflection,
            identity_revisions=cast(
                "tuple[BeliefRevisionRequest, ...]", identity_revisions
            ),
            identity_dissonance=cast(
                "tuple[IdentityDissonanceNotice, ...]", identity_dissonance
            ),
            causal_world_model=proposal.causal_world_model,
            theory_of_mind=proposal.theory_of_mind,
            reputation=proposal.reputation,
            territorial_claims=proposal.territorial_claims,
            group_formation=proposal.group_formation,
            social_norms=proposal.social_norms,
            possession_legitimacy=proposal.possession_legitimacy,
            structured_commitments=proposal.structured_commitments,
            subjective_valuations=proposal.subjective_valuations,
            scarcity_beliefs=proposal.scarcity_beliefs,
            acceptance_memories=proposal.acceptance_memories,
            social_conventions=proposal.social_conventions,
            artifact_interpretations=proposal.artifact_interpretations,
            semantic_naming=proposal.semantic_naming,
            symbolic_language=proposal.symbolic_language,
            translation=proposal.translation,
            institution_concepts=proposal.institution_concepts,
            office_concepts=proposal.office_concepts,
            organization_concepts=proposal.organization_concepts,
            organization_operations=proposal.organization_operations,
            market_institutions=proposal.market_institutions,
            emergent_prices=proposal.emergent_prices,
            credit_relationships=proposal.credit_relationships,
            accounting_ledger=proposal.accounting_ledger,
            organization_agency=proposal.organization_agency,
            formal_rules=proposal.formal_rules,
            disputes=disputes,
            evidence=evidence,
            representation=representation,
            diplomacy=diplomacy,
            organized_conflict=proposal.organized_conflict,
            borders=proposal.borders,
            migration_displacement=proposal.migration_displacement,
            collective_decisions=collective_decisions,
            mediation=mediation,
            mediation_authority=proposal.mediation_authority,
            institutional_memory=institutional_memory,
            institutional_decay=self._prepared_institutional_decay,
            cultural_narratives=proposal.cultural_narratives,
            developmental_knowledge=proposal.developmental_knowledge,
            mentorship=proposal.mentorship,
            cultural_features=proposal.cultural_features,
            practical_knowledge=proposal.practical_knowledge,
            competence_model=proposal.competence_model,
            declarative_advice=proposal.declarative_advice,
            recipe_beliefs=proposal.recipe_beliefs,
            territorial_audits=getattr(proposal.plan, "territorial_audits", None),
            organized_conflict_audits=getattr(
                proposal.plan, "organized_conflict_audits", None
            ),
            communication_intent=proposal.communication_intent,
            communication_intent_audit=proposal.communication_intent_audit,
            experiment_ledger=experiment_candidate,
            replication_ledger=replication_candidate,
            measurement_ledger=measurement_candidate,
            medical_belief_ledger=medical_candidate,
            commons_governance_ledger=commons_candidate,
            scientific_model_ledger=scientific_model_candidate,
            competing_theory_ledger=competing_theory_candidate,
            local_pressure_hypotheses=local_pressure_hypotheses,
            routine_policy=proposal.routine_policy,
            routine_attempt=proposal.routine_attempt,
        )
        _LOG.debug(
            "cognitive_loop_complete",
            extra={
                "cognition": {
                    "invocation_id": invocation_id,
                    "agent_id": agent_id,
                    "boundary_count": len(records),
                    "memory_update_count": len(updates),
                    "pending_access_count": len(proposal.memory.pending_accesses),
                    "reconstruction_count": len(proposal.memory.reconstructions),
                    "pending_write_count": 1 if proposal.memory.reconsolidation else 0,
                    "semanticization_pending": (
                        proposal.memory.pending_semanticization is not None
                    ),
                    "final_confidence": proposal.final_confidence,
                    "command_type": type(command).__name__,
                    "effective_matches_proposal": command == proposal.proposed_command,
                    "status": "completed",
                }
            },
        )
        _ = _STAGE_ORDER
        return result

    def _identity_revisions(
        self,
        *,
        proposal: CognitiveLoopProposal,
        updates: tuple[object, ...],
        consolidation: object | None,
        reflection: object | None,
        command: object,
    ) -> tuple[tuple[object, ...], tuple[object, ...]]:
        from agents.cognition.configuration import CognitionIdentityMode
        from agents.cognition.identity import (
            appraise_identity,
            detect_identity_dissonance,
            parse_identity_predicate,
            without_overlapping_identity_requests,
        )
        from social.relationships import DirectedRelationshipProfile

        if self._identity_mode is not CognitionIdentityMode.ENABLED:
            return (), ()
        snapshot = proposal.loop_input.snapshot
        memories = list(_tick_memories(proposal, updates))
        relationships = (
            ()
            if snapshot is None
            else tuple(
                item
                for item in snapshot.relationships
                if type(item) is DirectedRelationshipProfile
            )
        )
        beliefs = () if snapshot is None else snapshot.semantic_beliefs
        appraisal = appraise_identity(
            owner_id=proposal.agent_id,
            tick=proposal.loop_input.observation.tick,
            memories=tuple(memories),
            occurrences=proposal.loop_input.observation.occurrences,
            goals=proposal.goal_board.goals,
            relationships=relationships,
            futures=proposal.futures,
            beliefs=beliefs,
            self_model=proposal.self_state,
        )
        kept = without_overlapping_identity_requests(
            appraisal.requests,
            consolidation=consolidation,
            reflection=reflection,
        )
        aspect_counts: dict[str, int] = {}
        for request in kept:
            aspect, _provenance, _token = parse_identity_predicate(
                request.claim.predicate
            )
            aspect_counts[aspect.value] = aspect_counts.get(aspect.value, 0) + 1
        _LOG.debug(
            "identity_pending",
            extra={
                "request_count": len(kept),
                "aspect_counts": aspect_counts,
            },
        )
        selected_future_id = getattr(proposal.intention, "selected_future_id", None)
        dissonance = detect_identity_dissonance(
            owner_id=proposal.agent_id,
            tick=proposal.loop_input.observation.tick,
            command=command,
            goals=proposal.goal_board.goals,
            futures=proposal.futures,
            identity=proposal.self_state.identity,
            memories=tuple(memories),
            selected_future_id=(
                selected_future_id if type(selected_future_id) is str else None
            ),
            deferred=self._deferred_dissonance,  # type: ignore[arg-type]
        )
        self._deferred_dissonance = dissonance.deferred
        combined = without_overlapping_identity_requests(
            (*kept, *dissonance.requests),
            consolidation=consolidation,
            reflection=reflection,
        )
        return combined, dissonance.notices

    def _effective_reflection_policy(
        self, directive: CognitiveFidelityDirective | None
    ) -> ReflectionPolicy:
        from dataclasses import replace

        from agents.cognition.configuration import (
            CognitionBudgetMode,
            CognitionReflectionMode,
        )
        from agents.cognition.reflection import default_reflection_policy

        policy = self._reflection_policy
        if policy is None:
            policy = default_reflection_policy(
                allow_provider=(
                    self._reflection_mode is CognitionReflectionMode.LLM_ASSISTED
                    and (directive is None or directive.uses_provider)
                )
            )
        if directive is not None and not directive.reflection_allows_provider:
            policy = replace(policy, allow_provider=False)
        if self._cognitive_budget_mode is CognitionBudgetMode.ENFORCED:
            budget = self._cognitive_budget_policy
            assert budget is not None
            interval = max(
                policy.interval_ticks,
                policy.min_gap_ticks or policy.interval_ticks,
                budget.reflection_interval_ticks,
            )
            policy = replace(policy, interval_ticks=interval, min_gap_ticks=interval)
        return policy

    def reflection_allowed(
        self, *, fidelity_directive: CognitiveFidelityDirective | None
    ) -> bool:
        """Whether native reflection mode and fidelity admit this owner tick."""

        from agents.cognition.configuration import CognitionReflectionMode

        if self._reflection_mode is CognitionReflectionMode.DISABLED:
            return False
        return not (
            fidelity_directive is not None and fidelity_directive.reflection_suppressed
        )

    def scheduled_reflection_interval_if_due(
        self,
        *,
        tick: int,
        reflection_cursor: object | None,
        fidelity_directive: CognitiveFidelityDirective | None,
    ) -> int | None:
        from agents.cognition.reflection import (
            ReflectionCursor,
            scheduled_reflection_due,
        )

        if not self.reflection_allowed(fidelity_directive=fidelity_directive):
            return None
        if (
            reflection_cursor is not None
            and type(reflection_cursor) is not ReflectionCursor
        ):
            return None
        policy = self._effective_reflection_policy(fidelity_directive)
        if scheduled_reflection_due(tick, reflection_cursor, policy):
            return policy.interval_ticks
        return None

    async def _plan_reflection(
        self,
        *,
        proposal: CognitiveLoopProposal,
        updates: tuple[object, ...],
        consolidation: object | None,
        reflection_cursor: object | None,
        decision_journal: tuple[object, ...] | None,
    ) -> ReflectionPlan | None:
        from agents.cognition.configuration import CognitionReflectionMode
        from agents.cognition.models import EmotionDriverCode, MemoryUpdateKind
        from agents.cognition.reflection import (
            LLMReflectionSelector,
            ReflectionContext,
            ReflectionCursor,
            ReflectionEngine,
            ReflectionTriggerInput,
            SubjectiveDecisionRecord,
            _drop_consolidation_overlaps,
            drop_unprovenanced_candidates,
            log_reflection_aborted,
            materialize_reflection_candidates,
            plan_reflection,
        )
        from agents.models import GoalId, GoalStatus
        from memory.models import MemoryTrace
        from social.relationships import DirectedRelationshipProfile

        if not proposal.loop_input.reflection_allowed:
            return None
        mode = self._reflection_mode
        if mode is CognitionReflectionMode.DISABLED:
            return None
        directive = proposal.loop_input.fidelity_directive
        if directive is not None and directive.reflection_suppressed:
            return None
        effective_mode = mode
        if directive is not None and not directive.uses_provider:
            effective_mode = CognitionReflectionMode.DETERMINISTIC
        owner = proposal.agent_id
        observation = proposal.loop_input.observation
        tick = observation.tick
        from agents.cognition.budget import BudgetDimension, TickBudgetLedger

        ledger = self._tick_budget_ledger
        if type(ledger) is TickBudgetLedger:
            if ledger.check_timeout() or ledger.is_exhausted(
                BudgetDimension.REFLECTION
            ):
                ledger.mark_reflection_skipped()
                log_reflection_aborted(
                    owner_id=owner.value, tick=tick, reason_code="budget_exhausted"
                )
                return None
        if type(proposal.self_state) is not SelfModel:
            log_reflection_aborted(
                owner_id=owner.value, tick=tick, reason_code="invalid_type"
            )
            return None
        snapshot = proposal.loop_input.snapshot
        if snapshot is None or snapshot.owner_id != owner:
            log_reflection_aborted(
                owner_id=owner.value, tick=tick, reason_code="snapshot_missing"
            )
            return None
        policy = self._effective_reflection_policy(directive)
        cursor = reflection_cursor
        if cursor is None:
            cursor = ReflectionCursor(owner_id=owner)
        if type(cursor) is not ReflectionCursor:
            log_reflection_aborted(
                owner_id=owner.value, tick=tick, reason_code="invalid_type"
            )
            return None
        journal_items = () if decision_journal is None else decision_journal
        journal: list[SubjectiveDecisionRecord] = []
        for record in journal_items:
            if type(record) is not SubjectiveDecisionRecord:
                log_reflection_aborted(
                    owner_id=owner.value, tick=tick, reason_code="invalid_type"
                )
                return None
            if record.tick == tick and record.outcome_code.value == "unknown":
                continue
            journal.append(record)
        evaluation = proposal.emotional_state
        intensity = None
        if EmotionDriverCode.PASSTHROUGH not in evaluation.driver_codes:
            intensity = evaluation.state.max_intensity()
        occurrence_kinds = tuple(item.kind for item in observation.occurrences)
        failures = sum(
            1
            for item in observation.occurrences
            if item.actor_id == observation.observer_id and item.success is False
        )
        horizons = set(policy.major_goal_horizons)
        completed: list[GoalId] = []
        for goal in snapshot.goals:
            if goal.status is not GoalStatus.COMPLETED:
                continue
            if goal.horizon not in horizons:
                continue
            completed.append(goal.goal_id)
        masses = tuple(
            belief.confidence.contradiction_mass for belief in snapshot.semantic_beliefs
        )
        counts = tuple(
            belief.evidence_contradiction_count for belief in snapshot.semantic_beliefs
        )
        ordinals: list[tuple[str, str, int]] = []
        cited: list[str] = []
        for profile in snapshot.relationships:
            if type(profile) is not DirectedRelationshipProfile:
                continue
            if profile.source_id != owner:
                continue
            ordinals.append(
                (
                    profile.source_id.value,
                    profile.target_id.value,
                    profile.revision_ordinal,
                )
            )
            for dimension in profile.dimensions:
                for evidence in dimension.evidence:
                    cited.append(evidence.memory_ref)
        memories = list(snapshot.memories)
        for intent in updates:
            if (
                type(intent) is MemoryUpdateIntent
                and intent.kind is MemoryUpdateKind.WRITE_MEMORY
                and type(intent.memory) is MemoryTrace
            ):
                memories.append(intent.memory)
        try:
            matched = ReflectionEngine().triggers(
                ReflectionTriggerInput(
                    owner_id=owner,
                    tick=tick,
                    policy=policy,
                    cursor=cursor,
                    mode=effective_mode.value,
                    occurrence_kinds=occurrence_kinds,
                    emotion_max_intensity=intensity,
                    journal=tuple(journal),
                    observation_owner_failures=failures,
                    completed_goal_ids=tuple(completed),
                    contradiction_masses=masses,
                    contradiction_counts=counts,
                    relationship_ordinals=tuple(ordinals),
                )
            )
            if not matched.matched:
                if type(ledger) is TickBudgetLedger:
                    ledger.mark_reflection_skipped()
                return None
            from agents.cognition.configuration import CognitionIdentityMode
            from agents.cognition.identity import (
                IdentityState,
                reflection_cue_memory_ids,
            )

            identity = proposal.self_state.identity
            if (
                self._identity_mode is CognitionIdentityMode.ENABLED
                and type(identity) is IdentityState
            ):
                cues = reflection_cue_memory_ids(identity)
                cited.extend(cues)
                known = {trace.memory_id.value for trace in memories}
                preferred = sum(1 for item in dict.fromkeys(cues) if item in known)
                remaining = policy.max_memories - min(preferred, policy.max_memories)
                _LOG.debug(
                    "identity_reflection_cue",
                    extra={
                        "owner_id": owner.value,
                        "tick": tick,
                        "preferred_count": preferred,
                        "remaining_cap": remaining,
                    },
                )
            context = ReflectionContext(
                owner_id=owner,
                tick=tick,
                policy=policy,
                memories=tuple(memories),
                beliefs=snapshot.semantic_beliefs,
                goals=snapshot.goals,
                decisions=tuple(journal),
                owner_entity_id=observation.observer_id,
                cited_memory_ids=tuple(dict.fromkeys(cited)),
            )
            candidates = _drop_consolidation_overlaps(
                drop_unprovenanced_candidates(
                    context, materialize_reflection_candidates(context)
                ),
                consolidation,
            )
            selected_ids = None
            fallback_used = False
            if effective_mode is CognitionReflectionMode.LLM_ASSISTED:
                selector = self._reflection_selector
                if type(selector) is not LLMReflectionSelector:
                    selector = LLMReflectionSelector(None)
                selected_ids, fallback_used = await selector.select(
                    candidates,
                    policy=policy,
                    owner_id=owner,
                    tick=tick,
                )
            planned = plan_reflection(
                context=context,
                triggers=matched,
                mode=effective_mode.value,
                consolidation=consolidation,
                acknowledged_goal_ids=tuple(completed),
                selected_ids=selected_ids,
                fallback_used=fallback_used,
                causal_world_model=proposal.causal_world_model,
            )
            if type(ledger) is TickBudgetLedger:
                if planned is None or not matched:
                    ledger.mark_reflection_skipped()
                else:
                    ledger.mark_reflection_ran()
            return planned
        except (TypeError, ValueError):
            log_reflection_aborted(
                owner_id=owner.value, tick=tick, reason_code="schema_invalid"
            )
            return None

    async def _plan_sleep_consolidation(
        self,
        *,
        proposal: CognitiveLoopProposal,
        command: AgentCommand,
        updates: tuple[object, ...],
    ) -> OfflineConsolidationPlan | None:
        from dataclasses import replace as _policy_replace

        from agents.cognition.configuration import CognitionConsolidationMode
        from agents.cognition.consolidation import orchestrate_offline_consolidation
        from agents.cognition.models import MemoryUpdateIntent, MemoryUpdateKind
        from memory.models import OfflineConsolidationPolicy
        from world.actions import Sleep
        from world.models import LifeStatus

        mode = self._consolidation_mode
        directive = proposal.loop_input.fidelity_directive
        effective_mode = mode
        if directive is not None and not directive.uses_provider:
            if mode is CognitionConsolidationMode.LLM_ASSISTED:
                effective_mode = CognitionConsolidationMode.DETERMINISTIC
        terminal = proposal.perception.life_status is LifeStatus.DEAD
        is_sleep = type(command) is Sleep
        if mode is CognitionConsolidationMode.DISABLED or not is_sleep or terminal:
            if is_sleep or mode is not CognitionConsolidationMode.DISABLED:
                if mode is CognitionConsolidationMode.DISABLED:
                    reason = "disabled"
                elif terminal and is_sleep:
                    reason = "terminal"
                else:
                    reason = "not_sleep"
                _LOG.info(
                    "offline_consolidation_skipped reason=%s agent_id=%s tick=%s",
                    reason,
                    proposal.agent_id.value,
                    proposal.loop_input.observation.tick,
                )
            return None
        snapshot = proposal.loop_input.snapshot
        if snapshot is None:
            _LOG.error(
                "offline_consolidation_aborted agent_id=%s tick=%s "
                "reason_code=snapshot_missing",
                proposal.agent_id.value,
                proposal.loop_input.observation.tick,
            )
            return None
        write_intents = tuple(
            intent
            for intent in updates
            if type(intent) is MemoryUpdateIntent
            and intent.kind is MemoryUpdateKind.WRITE_MEMORY
        )
        policy = self._consolidation_policy
        if type(policy) is not OfflineConsolidationPolicy:
            policy = OfflineConsolidationPolicy(
                allow_provider=(
                    effective_mode is CognitionConsolidationMode.LLM_ASSISTED
                )
            )
        if directive is not None and not directive.uses_provider:
            policy = _policy_replace(policy, allow_provider=False)
        plan = orchestrate_offline_consolidation(
            snapshot=snapshot,
            self_model=proposal.self_state,
            write_intents=write_intents,
            tick=proposal.loop_input.observation.tick,
            mode=effective_mode.value,
            policy=policy,
        )
        if effective_mode is CognitionConsolidationMode.LLM_ASSISTED:
            from agents.cognition.consolidation import LLMOfflineConsolidationSelector

            selector = self._consolidation_selector
            if type(selector) is not LLMOfflineConsolidationSelector:
                selector = LLMOfflineConsolidationSelector(None)
            restricted = await selector.restrict(plan.selection, policy=policy)
            if restricted != plan.selection:
                plan = orchestrate_offline_consolidation(
                    snapshot=snapshot,
                    self_model=proposal.self_state,
                    write_intents=write_intents,
                    tick=proposal.loop_input.observation.tick,
                    mode=effective_mode.value,
                    policy=policy,
                    selection_override=restricted,
                )
        _LOG.debug(
            "offline_consolidation_pending agent_id=%s tick=%s mode=%s "
            "merge_count=%s strengthen_count=%s soft_forget_count=%s",
            proposal.agent_id.value,
            plan.audit.tick,
            effective_mode.value,
            plan.audit.merge_count,
            plan.audit.strengthen_count,
            plan.audit.soft_forget_count,
        )
        return plan

    def last_counterfactual_scenarios(self) -> tuple[object, ...]:
        """Scenarios from the latest prepare. Not a proposal field."""
        return self._last_counterfactual_scenarios

    def counterfactual_state(self) -> object:
        """Latest regret-like affect. Not an ``EmotionKind``."""
        return self._counterfactual_state

    def _counterfactual_bias(
        self, loop_input: CognitiveLoopInput, futures: object
    ) -> dict[str, float] | None:
        policy = self._counterfactual_policy
        scenarios = self._last_counterfactual_scenarios
        if policy is None or not scenarios:
            return None
        from agents.cognition.counterfactual import counterfactual_direction_bias

        members = getattr(futures, "futures", ())
        return counterfactual_direction_bias(
            scenarios,  # type: ignore[arg-type]
            members,
            bonus=policy.direction_bonus,
            owner_id=loop_input.agent_id,
            tick=loop_input.observation.tick,
        )

    def _merge_narrative_belief_uplift(
        self,
        *,
        proposal: CognitiveLoopProposal,
        updates: tuple[object, ...],
    ) -> tuple[object, ...]:
        from agents.cognition.configuration import CognitionCulturalNarrativeMode
        from agents.cognition.cultural_narratives import narrative_semantic_evidence

        if (
            self._cultural_narrative_mode
            is not CognitionCulturalNarrativeMode.DETERMINISTIC
        ):
            return updates
        requests = narrative_semantic_evidence(
            proposal.cultural_narratives,
            owner_id=proposal.agent_id,
            tick=proposal.loop_input.observation.tick,
            mode=self._cultural_narrative_mode,
            policy=self._cultural_narrative_policy,
        )
        if not requests:
            return updates
        extra = tuple(
            MemoryUpdateIntent(
                owner_id=proposal.agent_id,
                kind=MemoryUpdateKind.REVISE_SEMANTIC_BELIEF,
                belief_revision=request,
            )
            for request in requests
        )
        return (*updates, *extra)

    def _merge_counterfactual_conclusions(
        self,
        *,
        proposal: CognitiveLoopProposal,
        updates: tuple[object, ...],
        identity_revisions: tuple[object, ...],
    ) -> tuple[tuple[object, ...], tuple[object, ...]]:
        policy = self._counterfactual_policy
        scenarios = self._last_counterfactual_scenarios
        if policy is None or not scenarios:
            return updates, identity_revisions
        from agents.cognition.configuration import CognitionIdentityMode
        from agents.cognition.counterfactual import (
            counterfactual_belief_requests,
            counterfactual_relationship_requests,
        )
        from agents.cognition.identity import counterfactual_regret_request

        owner = proposal.agent_id
        tick = proposal.loop_input.observation.tick
        beliefs = counterfactual_belief_requests(
            scenarios,  # type: ignore[arg-type]
            policy=policy,
            owner_id=owner,
            tick=tick,
        )
        relationships = counterfactual_relationship_requests(
            scenarios,  # type: ignore[arg-type]
            policy=policy,
            owner_id=owner,
            tick=tick,
            resolve_counterpart=getattr(
                self._memory_updates, "_resolve_counterpart", None
            ),
        )
        extra: list[MemoryUpdateIntent] = []
        for request in beliefs:
            extra.append(
                MemoryUpdateIntent(
                    owner_id=owner,
                    kind=MemoryUpdateKind.REVISE_SEMANTIC_BELIEF,
                    belief_revision=request,
                )
            )
        for request in relationships:
            extra.append(
                MemoryUpdateIntent(
                    owner_id=owner,
                    kind=MemoryUpdateKind.REVISE_RELATIONSHIP,
                    relationship_revision=request,
                )
            )
        identity = identity_revisions
        if self._identity_mode is CognitionIdentityMode.ENABLED:
            regret = [
                request
                for scenario in scenarios
                if (
                    request := counterfactual_regret_request(
                        scenario, owner_id=owner, tick=tick
                    )
                )
                is not None
            ]
            identity = (*identity_revisions, *regret)
        return (*updates, *extra), identity

    def _consider(
        self,
        loop_input: CognitiveLoopInput,
        remembered_decisions: tuple[object, ...],
        *,
        memory: object,
        goal_board: object,
        self_model: object,
        budget_ledger: object | None = None,
    ) -> tuple[tuple[object, ...], int]:
        from agents.cognition.budget import BudgetDimension, TickBudgetLedger
        from agents.cognition.configuration import CognitionCounterfactualMode
        from agents.cognition.counterfactual import consider_counterfactuals

        if (
            self._counterfactual_mode is CognitionCounterfactualMode.DISABLED
            or self._counterfactual_policy is None
        ):
            return (), 0
        relationships: tuple[object, ...] = ()
        if loop_input.snapshot is not None:
            relationships = loop_input.snapshot.relationships
        skipped: list[int] = []
        scenarios = consider_counterfactuals(
            loop_input,
            remembered_decisions,  # type: ignore[arg-type]
            policy=self._counterfactual_policy,
            memory=memory,
            goal_board=goal_board,
            self_model=self_model,
            relationships=relationships,
            skipped_out=skipped,
        )
        if type(budget_ledger) is TickBudgetLedger and scenarios:
            kept: list[CounterfactualScenario] = []
            for scenario in scenarios:
                if budget_ledger.check_timeout():
                    break
                if budget_ledger.try_consume(BudgetDimension.BRANCHES, 1):
                    kept.append(scenario)
                else:
                    break
            dropped = len(scenarios) - len(kept)
            scenarios = tuple(kept)
            if dropped:
                skipped = [skipped[0] + dropped if skipped else dropped]
        return scenarios, skipped[0] if skipped else 0

    async def _rank_counterfactuals(
        self,
        loop_input: CognitiveLoopInput,
        scenarios: tuple[object, ...],
        *,
        provider: object | None = None,
        budget_ledger: object | None = None,
    ) -> tuple[object, ...]:
        _ = budget_ledger
        policy = self._counterfactual_policy
        self._counterfactual_fallback = False
        self._counterfactual_llm_calls = 0
        if policy is None or not policy.allow_provider or not scenarios:
            return scenarios
        from agents.cognition.counterfactual_selection import (
            rank_counterfactual_scenarios,
        )

        result = await rank_counterfactual_scenarios(
            scenarios,  # type: ignore[arg-type]
            policy,
            provider=provider if provider is not None else self._world_model_provider,
            owner_id=loop_input.agent_id.value,
            tick=loop_input.observation.tick,
        )
        self._counterfactual_fallback = result.fallback_used
        self._counterfactual_llm_calls = result.llm_call_count
        if result.fallback_used:
            return scenarios
        chosen = set(result.selected_ids)
        return tuple(
            item
            for item in scenarios
            if cast("CounterfactualScenario", item).scenario_id in chosen
        )

    def last_counterfactual_audit(
        self, *, owner_id: object, tick: int
    ) -> object | None:
        """Audit for the latest prepare. Disabled mode returns none."""
        from agents.cognition.configuration import CognitionCounterfactualMode
        from agents.cognition.counterfactual import build_counterfactual_audit
        from agents.models import AgentId

        if (
            self._counterfactual_mode is CognitionCounterfactualMode.DISABLED
            or self._counterfactual_policy is None
            or self._counterfactual_suppressed
            or type(owner_id) is not AgentId
        ):
            return None
        return build_counterfactual_audit(
            owner_id=owner_id,
            tick=tick,
            mode=self._counterfactual_mode.value,
            scenarios=self._last_counterfactual_scenarios,  # type: ignore[arg-type]
            skipped_count=self._counterfactual_skipped,
            llm_call_count=self._counterfactual_llm_calls,
            fallback_used=self._counterfactual_fallback,
        )

    async def run(
        self,
        loop_input: CognitiveLoopInput,
        *,
        invocation_id: str,
        remembered_decisions: tuple[object, ...] = (),
    ) -> CognitiveLoopResult:
        """Prepare then complete with the proposed command (one-call path)."""
        proposal = await self.prepare(
            loop_input,
            invocation_id=invocation_id,
            remembered_decisions=remembered_decisions,
        )
        return await self.complete(
            proposal, effective_command=proposal.proposed_command
        )

    def _make_fail(
        self,
        *,
        records: list[ComponentBoundaryRecord],
        invocation_id: str,
        agent_id: str,
    ) -> Callable[..., Never]:
        def fail(
            *,
            reason: CognitionFailureReason,
            kind: ComponentKind,
            ordinal: int,
            input_artifact: object,
            status: ComponentStatus = ComponentStatus.FAILED,
        ) -> Never:
            failure_reason = (
                CognitionFailureReason.CANCELLED
                if status is ComponentStatus.CANCELLED
                else reason
            )
            records.append(
                ComponentBoundaryRecord(
                    invocation_id=invocation_id,
                    component_kind=kind,
                    component_version=COMPONENT_VERSION,
                    ordinal=ordinal,
                    status=status,
                    confidence=0.0,
                    input_artifact=input_artifact,
                    output_artifact=None,
                    decision_metadata=DecisionMetadata(),
                    failure_reason=failure_reason,
                )
            )
            failure = CognitiveLoopFailure(
                invocation_id=invocation_id,
                agent_id=agent_id,
                reason=failure_reason,
                component_kind=kind,
                ordinal=ordinal,
                boundary_records=tuple(records),
            )
            _LOG.error(
                "cognitive_loop_failed",
                extra={"cognition": failure.log_fields()},
            )
            raise CognitiveLoopError(failure)

        return fail

    def _make_run_stage(
        self,
        *,
        loop_input: CognitiveLoopInput,
        records: list[ComponentBoundaryRecord],
        invocation_id: str,
        agent_id: str,
        fail: object,
    ) -> _StageRunner:
        async def run_stage(
            *,
            kind: ComponentKind,
            ordinal: int,
            input_artifact: object,
            awaitable: Awaitable[T],
            expected_type: type[T],
        ) -> T:
            _LOG.debug(
                "cognitive_stage_start",
                extra={
                    "cognition": {
                        "invocation_id": invocation_id,
                        "agent_id": agent_id,
                        "component_kind": kind.value,
                        "component_version": COMPONENT_VERSION,
                        "ordinal": ordinal,
                    }
                },
            )
            try:
                output = await awaitable
            except CancelledError:
                fail(  # type: ignore[operator]
                    reason=CognitionFailureReason.CANCELLED,
                    kind=kind,
                    ordinal=ordinal,
                    input_artifact=input_artifact,
                    status=ComponentStatus.CANCELLED,
                )
                raise  # pragma: no cover
            except Exception as exc:
                _LOG.error(
                    "cognitive_stage_failed error_type=%s",
                    type(exc).__name__,
                )
                fail(  # type: ignore[operator]
                    reason=CognitionFailureReason.COMPONENT_FAILED,
                    kind=kind,
                    ordinal=ordinal,
                    input_artifact=input_artifact,
                )
                raise  # pragma: no cover

            if type(output) is not expected_type:
                fail(  # type: ignore[operator]
                    reason=CognitionFailureReason.TYPE_MISMATCH,
                    kind=kind,
                    ordinal=ordinal,
                    input_artifact=input_artifact,
                )
            owner = getattr(output, "owner_id", None)
            if owner is not None and owner != loop_input.agent_id:
                fail(  # type: ignore[operator]
                    reason=CognitionFailureReason.OWNERSHIP,
                    kind=kind,
                    ordinal=ordinal,
                    input_artifact=input_artifact,
                )

            if kind is ComponentKind.MEMORY_UPDATE:
                if not isinstance(output, tuple):
                    fail(  # type: ignore[operator]
                        reason=CognitionFailureReason.TYPE_MISMATCH,
                        kind=kind,
                        ordinal=ordinal,
                        input_artifact=input_artifact,
                    )
                intents = cast(tuple[object, ...], output)
                for item in intents:
                    if type(item) is not MemoryUpdateIntent:
                        fail(  # type: ignore[operator]
                            reason=CognitionFailureReason.TYPE_MISMATCH,
                            kind=kind,
                            ordinal=ordinal,
                            input_artifact=input_artifact,
                        )
                    intent = cast(MemoryUpdateIntent, item)
                    if intent.owner_id != loop_input.agent_id:
                        fail(  # type: ignore[operator]
                            reason=CognitionFailureReason.OWNERSHIP,
                            kind=kind,
                            ordinal=ordinal,
                            input_artifact=input_artifact,
                        )
                confidence = 1.0
                metadata = DecisionMetadata(
                    selection_codes=(),
                    candidate_count=len(intents),
                )
                output_artifact: object = intents
            else:
                typed = cast(Any, output)
                confidence = float(typed.confidence)
                metadata_obj = typed.decision_metadata
                if type(metadata_obj) is not DecisionMetadata:
                    fail(  # type: ignore[operator]
                        reason=CognitionFailureReason.INVALID_OUTPUT,
                        kind=kind,
                        ordinal=ordinal,
                        input_artifact=input_artifact,
                    )
                metadata = metadata_obj
                output_artifact = output

            records.append(
                ComponentBoundaryRecord(
                    invocation_id=invocation_id,
                    component_kind=kind,
                    component_version=COMPONENT_VERSION,
                    ordinal=ordinal,
                    status=ComponentStatus.COMPLETED,
                    confidence=confidence,
                    input_artifact=input_artifact,
                    output_artifact=output_artifact,
                    decision_metadata=metadata,
                )
            )
            _LOG.debug(
                "cognitive_stage_complete",
                extra={
                    "cognition": {
                        "invocation_id": invocation_id,
                        "agent_id": agent_id,
                        "component_kind": kind.value,
                        "component_version": COMPONENT_VERSION,
                        "ordinal": ordinal,
                        "status": ComponentStatus.COMPLETED.value,
                        "confidence": confidence,
                        "boundary_count": len(records),
                    }
                },
            )
            return output

        return run_stage


def _reputation_agent(identity: object, entity_id: object) -> AgentId | None:
    from agents.models import AgentId

    owner_entity = getattr(identity, "owner_entity_id", None)
    owner_id = getattr(identity, "owner_id", None)
    if entity_id == owner_entity and type(owner_id) is AgentId:
        return owner_id
    for binding in getattr(identity, "counterparts", ()):
        if getattr(binding, "entity_id", None) == entity_id:
            agent_id = getattr(binding, "agent_id", None)
            if type(agent_id) is AgentId:
                return agent_id
    return None


def _build_naming_cue_summary(
    *,
    group_formation: object | None,
    social_norms: object | None,
    social_conventions: object | None,
) -> NamingCueSummary:
    """Duck-typed cue bag from already-updated group/norm/convention fields."""
    from agents.cognition.semantic_naming import NamingCueSummary

    group_ids: list[str] = []
    practice_actions: list[str] = []
    for concept in getattr(group_formation, "concepts", ()) or ():
        status = getattr(concept, "status", None)
        if str(getattr(status, "value", status)) != "active":
            continue
        concept_id = getattr(concept, "concept_id", None)
        if isinstance(concept_id, str) and concept_id:
            group_ids.append(concept_id)
    for belief in getattr(social_conventions, "beliefs", ()) or ():
        status = getattr(belief, "status", None)
        if str(getattr(status, "value", status)) != "active":
            continue
        content = getattr(belief, "content", None)
        action = getattr(content, "usual_action", None)
        if isinstance(action, str) and action:
            practice_actions.append(action)
    for belief in getattr(social_norms, "beliefs", ()) or ():
        status = getattr(belief, "status", None)
        if str(getattr(status, "value", status)) != "active":
            continue
        expectation = getattr(belief, "expectation", None)
        action = getattr(expectation, "action", None)
        if action is None:
            action = getattr(expectation, "action_kind", None)
        if action is None:
            pattern = getattr(belief, "pattern", None)
            action = getattr(pattern, "expected_action", None)
        if isinstance(action, str) and action:
            practice_actions.append(action)
        else:
            action_value = getattr(action, "value", None)
            if isinstance(action_value, str):
                practice_actions.append(action_value)
    return NamingCueSummary(
        group_concept_ids=tuple(group_ids),
        practice_action_kinds=tuple(practice_actions),
    )


def _build_narrative_cue_summary(
    *,
    artifact_interpretations: object | None,
    retrieve_context: object | None,
    observation: object | None = None,
    durable_records_active: bool = False,
) -> NarrativeCueSummary:
    """Duck-typed cue bag from prepared artifacts and retrieve reconstructions."""
    from agents.cognition.cultural_narratives import (
        NarrativeCueSummary,
        NarrativeRecordCue,
    )

    distorted: list[tuple[str, bool, int, int]] = []
    for entry in getattr(artifact_interpretations, "interpretations", ()) or ():
        artifact_id = getattr(entry, "artifact_id", None)
        artifact_id = getattr(artifact_id, "value", artifact_id)
        if not isinstance(artifact_id, str) or not artifact_id:
            continue
        distorted_flag = bool(getattr(entry, "distorted", False))
        reading_relations = getattr(entry, "reading_relations", ()) or ()
        mark_relations = getattr(entry, "mark_relations", ()) or ()
        # Also accept count fields if present.
        reading_count = getattr(entry, "reading_relation_count", None)
        mark_count = getattr(entry, "mark_relation_count", None)
        if not isinstance(reading_count, int):
            reading_count = len(reading_relations)
        if not isinstance(mark_count, int):
            mark_count = len(mark_relations)
        distorted.append(
            (artifact_id, distorted_flag, int(reading_count), int(mark_count))
        )
    reconstructions: list[
        tuple[str, tuple[str, ...], tuple[str, ...], tuple[tuple[str, str, str], ...]]
    ] = []
    for item in getattr(retrieve_context, "reconstructions", ()) or ():
        reconstruction_id = getattr(item, "reconstruction_id", None)
        reconstruction_id = getattr(reconstruction_id, "value", reconstruction_id)
        if not isinstance(reconstruction_id, str) or not reconstruction_id:
            continue
        source_ids: list[str] = []
        for mid in getattr(item, "source_memory_ids", ()) or ():
            value = getattr(mid, "value", mid)
            if isinstance(value, str) and value:
                source_ids.append(value)
        concepts: list[str] = []
        for concept in getattr(item, "concepts", ()) or ():
            token = getattr(concept, "concept", None)
            if isinstance(token, str) and _NARRATIVE_TOKEN_RE.fullmatch(token):
                concepts.append(token)
            elif isinstance(concept, str) and _NARRATIVE_TOKEN_RE.fullmatch(concept):
                concepts.append(concept)
        relations: list[tuple[str, str, str]] = []
        for rel in getattr(item, "relations", ()) or ():
            subject = getattr(rel, "subject", None)
            predicate = getattr(rel, "predicate", None)
            obj = getattr(rel, "object", None)
            subject_token = getattr(subject, "concept", None) or getattr(
                subject, "value", subject
            )
            object_token = getattr(obj, "concept", None) or getattr(obj, "value", obj)
            if (
                isinstance(subject_token, str)
                and isinstance(predicate, str)
                and isinstance(object_token, str)
                and _NARRATIVE_TOKEN_RE.fullmatch(subject_token)
                and _NARRATIVE_TOKEN_RE.fullmatch(predicate)
                and _NARRATIVE_TOKEN_RE.fullmatch(object_token)
            ):
                relations.append((subject_token, predicate, object_token))
        reconstructions.append(
            (
                reconstruction_id,
                tuple(source_ids),
                tuple(concepts),
                tuple(relations),
            )
        )
    records: list[NarrativeRecordCue] = []
    if durable_records_active:
        for entry in getattr(artifact_interpretations, "interpretations", ()) or ():
            artifact_id = getattr(entry, "artifact_id", None)
            record_id = getattr(artifact_id, "value", artifact_id)
            if not isinstance(record_id, str) or not record_id:
                continue
            revision = getattr(entry, "observed_revision", None)
            source_tick = getattr(entry, "source_tick", None)
            if not isinstance(revision, int) or isinstance(revision, bool):
                continue
            if not isinstance(source_tick, int) or isinstance(source_tick, bool):
                continue
            record_concepts: list[str] = []
            for mark in getattr(entry, "reading_marks", ()) or ():
                token = getattr(mark, "value", mark)
                if isinstance(token, str) and _NARRATIVE_TOKEN_RE.fullmatch(token):
                    record_concepts.append(token)
            record_relations: list[tuple[str, str, str]] = []
            for relation in getattr(entry, "reading_relations", ()) or ():
                subject = getattr(relation, "subject", None)
                predicate = getattr(relation, "predicate", None)
                obj = getattr(relation, "object", None)
                if (
                    isinstance(subject, str)
                    and isinstance(predicate, str)
                    and isinstance(obj, str)
                    and _NARRATIVE_TOKEN_RE.fullmatch(subject)
                    and _NARRATIVE_TOKEN_RE.fullmatch(predicate)
                    and _NARRATIVE_TOKEN_RE.fullmatch(obj)
                ):
                    record_relations.append((subject, predicate, obj))
            integrity = getattr(entry, "integrity", None)
            integrity = getattr(integrity, "value", integrity)
            copy_generation = getattr(entry, "copy_generation", None)
            annotation_revisions = getattr(entry, "annotation_revisions", None)
            if copy_generation is not None and (
                not isinstance(copy_generation, int)
                or isinstance(copy_generation, bool)
                or copy_generation < 0
            ):
                copy_generation = None
            if annotation_revisions is not None and (
                not isinstance(annotation_revisions, int)
                or isinstance(annotation_revisions, bool)
                or annotation_revisions < 0
            ):
                annotation_revisions = None
            if integrity is not None and not isinstance(integrity, str):
                integrity = None
            records.append(
                NarrativeRecordCue(
                    record_id=record_id,
                    observed_revision=revision,
                    source_tick=source_tick,
                    distorted=bool(getattr(entry, "distorted", False)),
                    copy_generation=copy_generation,
                    integrity=integrity,
                    annotation_revisions=annotation_revisions,
                    lost_mark_count=max(
                        0, int(getattr(entry, "lost_mark_count", 0) or 0)
                    ),
                    concepts=tuple(dict.fromkeys(record_concepts)),
                    relations=tuple(dict.fromkeys(record_relations)),
                    authored=bool(getattr(entry, "authored", False)),
                )
            )
    for occurrence in getattr(observation, "occurrences", ()) or ():
        kind = getattr(occurrence, "kind", None)
        if kind not in {
            "artifact_damaged",
            "artifact_partially_lost",
            "artifact_destroyed",
        }:
            continue
        facts = getattr(occurrence, "public_facts", {}) or {}
        record_id = facts.get("artifact_id")
        revision = facts.get("content_revision")
        integrity = facts.get("integrity")
        integrity = getattr(integrity, "value", integrity)
        if not isinstance(record_id, str) or not record_id:
            continue
        if not isinstance(revision, int) or isinstance(revision, bool):
            continue
        if integrity is None:
            integrity = "destroyed" if kind == "artifact_destroyed" else "damaged"
        if not isinstance(integrity, str):
            continue
        records.append(
            NarrativeRecordCue(
                record_id=record_id,
                observed_revision=revision,
                source_tick=max(0, revision),
                integrity=integrity,
                concepts=("record", f"revision_{min(revision, 99)}"),
            )
        )
    return NarrativeCueSummary(
        distorted_artifacts=tuple(distorted),
        reconstructions=tuple(reconstructions),
        records=tuple(records),
    )


def _accepted_keywords(
    method: Callable[..., object], **options: object
) -> dict[str, object]:
    """Pass keywords the injected callable actually accepts."""
    return _planner_options(method, **options)


def _planner_options(
    plan: Callable[..., object], **options: object
) -> dict[str, object]:
    """Pass planner keywords the injected planner actually accepts."""
    parameters = signature(plan).parameters
    accepts_extra = any(
        parameter.kind is Parameter.VAR_KEYWORD for parameter in parameters.values()
    )
    if accepts_extra:
        return dict(options)
    return {key: value for key, value in options.items() if key in parameters}
