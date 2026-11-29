"""Per-agent runtime lifecycle bridging cognition and WorldEngine admission.

Owns start/active/terminal transitions, builds perspectives, invokes
``CognitiveLoop``, applies owner-scoped memory update intents, and constructs
``ActionSubmission`` values from a caller-supplied ``TickToken``. Never calls
private world admission/operations and never exposes ``TickToken`` to cognition.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final, Protocol, cast

from agents.cognition.fidelity import CognitiveFidelityDirective
from agents.cognition.loop import CognitiveLoop, CognitiveLoopError
from agents.cognition.models import (
    AgentEmotionalState,
    CognitiveLoopInput,
    CognitiveLoopProposal,
    CognitiveLoopResult,
    ComponentKind,
    EmotionalStateEvaluation,
    GoalBoard,
    GoalTransitionIntent,
    GoalTransitionIntentReason,
    InternalAgentState,
    MemoryUpdateIntent,
    MemoryUpdateKind,
)
from agents.cognition.routine_policies import RoutineDirective
from agents.models import Agent, AgentId, GoalOutcomeKind, GoalStatus
from llm.routing import (
    ModelSelectionPhase,
    ModelSelectionReceipt,
    capture_scope,
)
from memory.beliefs import BeliefRevisionRequest
from memory.contracts import (
    BeliefReader,
    BeliefWriter,
    MemoryReader,
    MemoryService,
    MemoryWriter,
    SemanticBeliefReader,
)
from memory.models import (
    Belief,
    MemoryAccessReceipt,
    MemoryMutationBatch,
    MemoryTrace,
)
from memory.service import MemoryServiceError
from simulation.bootstrap import RegistrationTranslator
from simulation.cognition_trace import (
    CognitionTraceRepository,
    NullCognitionTraceRepository,
    cognition_trace_sampled,
    maybe_append_cognition_trace,
)
from simulation.evidence import GoalRevisionRecord, encode_goal_transition_receipt
from simulation.lifecycle import ActionSubmission, TickToken, require_action_submission
from simulation.models import RunId
from simulation.perception import build_perspective
from simulation.runner_models import (
    CognitionTraceSpec,
    GoalTransitionReasonCode,
    GoalTransitionReceipt,
)
from simulation.subjective_state import (
    SubjectiveMutationBatch,
    SubjectiveStateError,
    SubjectiveStateService,
    subjective_operation_id,
)
from social.contracts import RelationshipReader
from social.models import CommunicationEnvelope
from social.relationships import RelationshipRevisionRequest
from world.actions import AgentCommand, agent_command_tag, require_agent_command
from world.identifiers import require_stable_id
from world.models import LifeStatus
from world.observations import Observation, ObservationAudienceRole

if TYPE_CHECKING:
    from agents.cognition.counterfactual import RememberedDecision
    from agents.cognition.identity import IdentityCursor
    from agents.cognition.reflection import (
        DecisionOutcomeCode,
        SubjectiveDecisionRecord,
    )
    from simulation.civilization_capture import CivilizationOwnerInventory
    from simulation.cultural_evidence import (
        CulturalChannelExport,
        CulturalOwnerExport,
    )
    from simulation.fork_checkpoint import AgentRuntimeForkState
    from simulation.persistence import ScientificEvidenceRepository

__all__ = [
    "AgentRuntime",
    "AgentRuntimeError",
    "AgentRuntimeErrorCode",
    "AgentRuntimeStatus",
    "AgentStepResult",
    "InboxSource",
    "InvocationIdSource",
    "PendingRuntimeFinalization",
    "PreparedObservation",
    "pending_from_finalization_command",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.agent_runtime")


class AgentRuntimeStatus(StrEnum):
    """Closed runtime lifecycle states."""

    CREATED = "created"
    ACTIVE = "active"
    TERMINAL = "terminal"


class AgentRuntimeErrorCode(StrEnum):
    """Stable lifecycle failure codes for WARN/ERROR logs."""

    NOT_STARTED = "not_started"
    ALREADY_STARTED = "already_started"
    TERMINAL = "terminal"
    DUPLICATE_OBSERVATION = "duplicate_observation"
    OWNERSHIP = "ownership"
    COGNITION_FAILED = "cognition_failed"
    INVALID_UPDATE = "invalid_update"
    INVALID_INPUT = "invalid_input"
    MEMORY_APPLY_FAILED = "memory_apply_failed"
    SUBJECTIVE_APPLY_FAILED = "subjective_apply_failed"
    PENDING_EXISTS = "pending_exists"
    PENDING_MISSING = "pending_missing"
    PENDING_MISMATCH = "pending_mismatch"
    FINALIZE_IDEMPOTENT = "finalize_idempotent"
    RECOVERY_CORRUPT = "recovery_corrupt"
    RECOVERY_LEGACY = "recovery_legacy"


class AgentRuntimeError(Exception):
    """Fail-closed runtime error with metadata-only public surface."""

    def __init__(
        self,
        code: AgentRuntimeErrorCode,
        *,
        agent_id: str,
        invocation_id: str | None = None,
        tick: int | None = None,
    ) -> None:
        if type(code) is not AgentRuntimeErrorCode:
            raise TypeError("code must be AgentRuntimeErrorCode")
        self.code = code
        self.agent_id = agent_id
        self.invocation_id = invocation_id
        self.tick = tick
        parts = [f"code={code.value}", f"agent_id={agent_id}"]
        if invocation_id is not None:
            parts.append(f"invocation_id={invocation_id}")
        if tick is not None:
            parts.append(f"tick={tick}")
        super().__init__(",".join(parts))

    def log_fields(self) -> dict[str, object]:
        fields: dict[str, object] = {
            "code": self.code.value,
            "agent_id": self.agent_id,
        }
        if self.invocation_id is not None:
            fields["invocation_id"] = self.invocation_id
        if self.tick is not None:
            fields["tick"] = self.tick
        return fields

    def __repr__(self) -> str:
        return f"AgentRuntimeError({self})"


class InboxSource(Protocol):
    """Out-of-band social inbox for one agent (may return empty)."""

    def envelopes_for(self, agent_id: AgentId) -> Sequence[CommunicationEnvelope]: ...


class InvocationIdSource(Protocol):
    """Deterministic opaque invocation id allocator."""

    def next_id(self, *, agent_id: AgentId, tick: int) -> str: ...


@dataclass(frozen=True, slots=True)
class PreparedObservation:
    """Deliberation-only result. No subjective mutation has occurred."""

    observation_key: tuple[int, int]
    tick: int
    invocation_id: str
    token: TickToken
    proposal: CognitiveLoopProposal
    prior_status: AgentRuntimeStatus
    model_selections: tuple[ModelSelectionReceipt, ...] = ()
    model_selections_truncated: bool = False

    def __post_init__(self) -> None:
        require_stable_id("PreparedObservation.invocation_id", self.invocation_id)
        if type(self.proposal) is not CognitiveLoopProposal:
            raise TypeError("proposal must be CognitiveLoopProposal")
        if type(self.token) is not TickToken:
            raise TypeError("token must be TickToken")
        if type(self.prior_status) is not AgentRuntimeStatus:
            raise TypeError("prior_status must be AgentRuntimeStatus")

    def __repr__(self) -> str:
        return (
            f"PreparedObservation(invocation_id={self.invocation_id!r}, "
            f"tick={self.tick}, status={self.prior_status.value!r})"
        )


@dataclass(frozen=True, slots=True)
class PendingRuntimeFinalization:
    """Detached runtime transition awaiting post-objective finalize."""

    observation_key: tuple[int, int]
    tick: int
    invocation_id: str
    submission: ActionSubmission
    loop_result: CognitiveLoopResult
    prior_status: AgentRuntimeStatus
    next_status: AgentRuntimeStatus
    next_internal_state: InternalAgentState
    subjective_batch: SubjectiveMutationBatch | None
    effective_command_kind: str
    integrity_hash: str
    has_futures_boundary: bool = False
    finalized: bool = False

    def __post_init__(self) -> None:
        require_stable_id(
            "PendingRuntimeFinalization.invocation_id", self.invocation_id
        )
        object.__setattr__(
            self, "submission", require_action_submission(self.submission)
        )
        if type(self.loop_result) is not CognitiveLoopResult:
            raise TypeError("loop_result must be CognitiveLoopResult")
        if type(self.next_internal_state) is not InternalAgentState:
            raise TypeError("next_internal_state must be InternalAgentState")
        require_stable_id(
            "PendingRuntimeFinalization.effective_command_kind",
            self.effective_command_kind,
        )
        require_stable_id(
            "PendingRuntimeFinalization.integrity_hash", self.integrity_hash
        )
        if type(self.has_futures_boundary) is not bool:
            raise TypeError("has_futures_boundary must be bool")
        if type(self.finalized) is not bool:
            raise TypeError("finalized must be bool")

    def __repr__(self) -> str:
        return (
            f"PendingRuntimeFinalization(invocation_id={self.invocation_id!r}, "
            f"tick={self.tick}, command_kind={self.effective_command_kind!r}, "
            f"finalized={self.finalized})"
        )

    def to_finalization_command(self, *, run_id: object) -> object:
        """Build the durable finalization command for this pending transition."""
        from simulation.models import RunId
        from simulation.run_control import (
            FINALIZATION_COMMAND_CODEC_VERSION,
            FINALIZATION_COMMAND_CODEC_VERSION_V2,
            FINALIZATION_COMMAND_CODEC_VERSION_V4,
            FinalizationCommand,
        )

        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        legacy_beliefs: list[Belief] = []
        for intent in self.loop_result.memory_update_intents:
            if (
                intent.kind is MemoryUpdateKind.WRITE_BELIEF
                and intent.belief is not None
            ):
                legacy_beliefs.append(intent.belief)
        delivery_id = f"{run_id.value}:{self.invocation_id}:delivery"
        content_material = (
            f"{run_id.value}|{self.invocation_id}|{self.integrity_hash}|tick"
        ).encode()
        delivery_hash = hashlib.sha256(content_material).hexdigest()
        if len(delivery_id) > 128:
            # Long matrix/cell run ids must not exceed the delivery contract.
            delivery_id = f"delivery:{delivery_hash[:96]}"
        replication_candidate = getattr(self.loop_result, "replication_ledger", None)
        experiment_candidate = getattr(self.loop_result, "experiment_ledger", None)
        measurement_candidate = getattr(self.loop_result, "measurement_ledger", None)
        scientific_model_candidate = getattr(
            self.loop_result, "scientific_model_ledger", None
        )
        competing_theory_candidate = getattr(
            self.loop_result, "competing_theory_ledger", None
        )
        medical_candidate = getattr(self.loop_result, "medical_belief_ledger", None)
        commons_candidate = getattr(self.loop_result, "commons_governance_ledger", None)
        if commons_candidate is not None:
            from simulation.run_control import (
                FINALIZATION_COMMAND_CODEC_VERSION_V7,
            )

            codec_version = FINALIZATION_COMMAND_CODEC_VERSION_V7
        elif medical_candidate is not None:
            from simulation.run_control import (
                FINALIZATION_COMMAND_CODEC_VERSION_V6,
            )

            codec_version = FINALIZATION_COMMAND_CODEC_VERSION_V6
        elif competing_theory_candidate is not None:
            from simulation.run_control import (
                FINALIZATION_COMMAND_CODEC_VERSION_V5,
            )

            codec_version = FINALIZATION_COMMAND_CODEC_VERSION_V5
        elif scientific_model_candidate is not None:
            codec_version = FINALIZATION_COMMAND_CODEC_VERSION_V4
        elif measurement_candidate is not None:
            from simulation.run_control import (
                FINALIZATION_COMMAND_CODEC_VERSION_V3,
            )

            codec_version = FINALIZATION_COMMAND_CODEC_VERSION_V3
        elif replication_candidate is not None:
            codec_version = FINALIZATION_COMMAND_CODEC_VERSION_V2
        else:
            codec_version = FINALIZATION_COMMAND_CODEC_VERSION
        return FinalizationCommand(
            codec_version=codec_version,
            run_id=run_id,
            agent_id=self.submission.agent_id,
            tick=self.tick,
            invocation_id=self.invocation_id,
            observation_key=self.observation_key,
            prior_status=self.prior_status,
            next_status=self.next_status,
            effective_command_kind=self.effective_command_kind,
            integrity_hash=self.integrity_hash,
            next_internal_state=self.next_internal_state,
            submission=self.submission,
            subjective_batch=self.subjective_batch,
            has_futures_boundary=self.has_futures_boundary,
            final_confidence=self.loop_result.final_confidence,
            legacy_belief_writes=tuple(legacy_beliefs),
            delivery_id=delivery_id,
            delivery_content_hash=delivery_hash,
            delivery_acknowledged=False,
            replication_ledger=replication_candidate,
            experiment_ledger=experiment_candidate,
            measurement_ledger=measurement_candidate,
            scientific_model_ledger=scientific_model_candidate,
            competing_theory_ledger=competing_theory_candidate,
            medical_belief_ledger=medical_candidate,
            commons_governance_ledger=commons_candidate,
        )


def pending_from_finalization_command(command: object) -> PendingRuntimeFinalization:
    """Rehydrate a pending transition from a durable finalization command."""
    from memory.models import Belief
    from simulation.run_control import FinalizationCommand

    if type(command) is not FinalizationCommand:
        raise TypeError("command must be FinalizationCommand")
    intents: list[MemoryUpdateIntent] = []
    for belief in command.legacy_belief_writes:
        if type(belief) is not Belief:
            raise TypeError("legacy_belief_writes entries must be Belief")
        intents.append(
            MemoryUpdateIntent(
                owner_id=command.agent_id,
                kind=MemoryUpdateKind.WRITE_BELIEF,
                belief=belief,
            )
        )
    loop_result = CognitiveLoopResult(
        invocation_id=command.invocation_id,
        agent_id=command.agent_id,
        command=command.submission.command,
        boundary_records=(),
        memory_update_intents=tuple(intents),
        final_confidence=command.final_confidence,
        internal_state=command.next_internal_state,
        pending_accesses=(),
        pending_reconsolidation=None,
        experiment_ledger=command.experiment_ledger,
        replication_ledger=command.replication_ledger,
        measurement_ledger=command.measurement_ledger,
        scientific_model_ledger=command.scientific_model_ledger,
        competing_theory_ledger=command.competing_theory_ledger,
        medical_belief_ledger=command.medical_belief_ledger,
        commons_governance_ledger=command.commons_governance_ledger,
    )
    return PendingRuntimeFinalization(
        observation_key=command.observation_key,
        tick=command.tick,
        invocation_id=command.invocation_id,
        submission=command.submission,
        loop_result=loop_result,
        prior_status=command.prior_status,
        next_status=command.next_status,
        next_internal_state=command.next_internal_state,
        subjective_batch=command.subjective_batch,
        effective_command_kind=command.effective_command_kind,
        integrity_hash=command.integrity_hash,
        has_futures_boundary=command.has_futures_boundary,
    )


@dataclass(frozen=True, slots=True)
class AgentStepResult:
    """Immutable result of one observation processing attempt."""

    status: AgentRuntimeStatus
    invocation_id: str | None
    tick: int
    submission: ActionSubmission | None
    loop_result: CognitiveLoopResult | None
    terminal: bool

    def __post_init__(self) -> None:
        if type(self.status) is not AgentRuntimeStatus:
            raise TypeError("status must be AgentRuntimeStatus")
        if self.invocation_id is not None:
            require_stable_id("AgentStepResult.invocation_id", self.invocation_id)
        if type(self.terminal) is not bool:
            raise TypeError("terminal must be bool")
        if self.submission is not None:
            object.__setattr__(
                self, "submission", require_action_submission(self.submission)
            )
        if (
            self.loop_result is not None
            and type(self.loop_result) is not CognitiveLoopResult
        ):
            raise TypeError("loop_result must be CognitiveLoopResult or None")

    def __repr__(self) -> str:
        return (
            f"AgentStepResult(status={self.status.value!r}, "
            f"invocation_id={self.invocation_id!r}, tick={self.tick}, "
            f"has_submission={self.submission is not None}, "
            f"terminal={self.terminal})"
        )


class EmptyInbox:
    """Default inbox source with no envelopes."""

    def envelopes_for(self, agent_id: AgentId) -> Sequence[CommunicationEnvelope]:
        _ = agent_id
        return ()


class SequentialInvocationIds:
    """Deterministic invocation ids: ``{agent}-{tick}-{n}``."""

    __slots__ = ("_counts",)

    def __init__(self) -> None:
        self._counts: dict[tuple[str, int], int] = {}

    def next_id(self, *, agent_id: AgentId, tick: int) -> str:
        key = (agent_id.value, tick)
        n = self._counts.get(key, 0)
        self._counts[key] = n + 1
        return f"{agent_id.value}-t{tick}-i{n}"


class AgentRuntime:
    """Trusted per-agent composition boundary for cognition and submission."""

    __slots__ = (
        "_acceptance_memories",
        "_accounting_ledger",
        "_advice",
        "_agent",
        "_applied_identity_operation_ids",
        "_applied_reflection_operation_ids",
        "_artifact_interpretations",
        "_belief_reader",
        "_belief_writer",
        "_borders",
        "_causal_world_model",
        "_cognition_trace_repository",
        "_cognition_trace_spec",
        "_cognitive_budget_audits",
        "_collective_decisions",
        "_communication_intent_audits",
        "_competence",
        "_counterfactual_audits",
        "_counterfactual_capture",
        "_counterfactual_state",
        "_credit_relationships",
        "_cultural_feature_audits",
        "_cultural_features",
        "_cultural_fresh_channels",
        "_cultural_narratives",
        "_cultural_restored",
        "_decision_journal",
        "_developmental_audits",
        "_developmental_knowledge",
        "_diplomacy",
        "_disputes",
        "_emergent_prices",
        "_emotional_state",
        "_evidence",
        "_finalized_hashes",
        "_formal_rules",
        "_goal_revision_counters",
        "_group_formation",
        "_identity_cursor",
        "_inbox",
        "_institution_concepts",
        "_institutional_decay",
        "_institutional_memory",
        "_internal_state",
        "_invocation_ids",
        "_last_observation_key",
        "_loop",
        "_market_institutions",
        "_mediation",
        "_memory_reader",
        "_memory_service",
        "_memory_writer",
        "_mentorship",
        "_mentorship_audits",
        "_migration_displacement",
        "_mind_audits",
        "_office_concepts",
        "_offline_consolidation_audits",
        "_organization_agency",
        "_organization_concepts",
        "_organization_operations",
        "_organized_conflict",
        "_pending",
        "_possession_legitimacy",
        "_practical_knowledge",
        "_practical_knowledge_audits",
        "_processed_invocations",
        "_prospective_audits",
        "_recipe_beliefs",
        "_reflection_audits",
        "_reflection_capture",
        "_reflection_cursor",
        "_relationship_reader",
        "_remembered_decisions",
        "_replay_integrity_guard",
        "_representation",
        "_reputation",
        "_retired",
        "_routed_trace_enabled",
        "_run_id",
        "_scarcity_beliefs",
        "_scientific_evidence",
        "_semantic_belief_reader",
        "_semantic_naming",
        "_social_conventions",
        "_social_norms",
        "_status",
        "_structured_commitments",
        "_subjective_state",
        "_subjective_valuations",
        "_symbolic_language",
        "_terminal_tick",
        "_territorial_claims",
        "_theory_of_mind",
        "_translation",
        "_translator",
        "_world_model_audits",
    )

    def __init__(
        self,
        *,
        agent: Agent,
        translator: RegistrationTranslator,
        cognitive_loop: CognitiveLoop,
        memory_reader: MemoryReader,
        memory_writer: MemoryWriter,
        belief_reader: BeliefReader,
        belief_writer: BeliefWriter,
        memory_service: MemoryService | None = None,
        semantic_belief_reader: SemanticBeliefReader | None = None,
        relationship_reader: RelationshipReader | None = None,
        subjective_state: SubjectiveStateService | None = None,
        inbox_source: InboxSource | None = None,
        invocation_id_source: InvocationIdSource | None = None,
        run_id: RunId | None = None,
        cognition_trace_repository: CognitionTraceRepository | None = None,
        cognition_trace_spec: CognitionTraceSpec | None = None,
        scientific_evidence: ScientificEvidenceRepository | None = None,
        replay_integrity_guard: object | None = None,
        routed_trace_enabled: bool = False,
    ) -> None:
        if type(agent) is not Agent:
            raise TypeError("agent must be Agent")
        if type(translator) is not RegistrationTranslator:
            raise TypeError("translator must be RegistrationTranslator")
        if type(cognitive_loop) is not CognitiveLoop:
            raise TypeError("cognitive_loop must be CognitiveLoop")
        if run_id is not None and type(run_id) is not RunId:
            raise TypeError("run_id must be RunId or None")
        if cognition_trace_repository is not None and not hasattr(
            cognition_trace_repository, "append_invocation"
        ):
            raise TypeError(
                "cognition_trace_repository must implement CognitionTraceRepository"
            )
        if cognition_trace_spec is not None and type(cognition_trace_spec) is not (
            CognitionTraceSpec
        ):
            raise TypeError("cognition_trace_spec must be CognitionTraceSpec or None")
        if scientific_evidence is not None and not hasattr(
            scientific_evidence, "append_goal_revision"
        ):
            raise TypeError(
                "scientific_evidence must implement ScientificEvidenceRepository"
            )
        self._agent = agent
        self._translator = translator
        self._loop = cognitive_loop
        if replay_integrity_guard is not None and not hasattr(
            replay_integrity_guard, "failed"
        ):
            raise TypeError("replay_integrity_guard must expose failed")
        self._replay_integrity_guard = replay_integrity_guard
        if type(routed_trace_enabled) is not bool:
            raise TypeError("routed_trace_enabled must be bool")
        self._routed_trace_enabled = routed_trace_enabled
        self._retired: object | None = None
        self._terminal_tick: int | None = None
        self._memory_reader = memory_reader
        self._memory_writer = memory_writer
        self._belief_reader = belief_reader
        self._belief_writer = belief_writer
        self._memory_service = memory_service
        self._offline_consolidation_audits: list[object] = []
        self._reflection_audits: list[object] = []
        self._world_model_audits: list[object] = []
        self._developmental_audits: list[object] = []
        self._mentorship_audits: list[object] = []
        self._cultural_feature_audits: list[object] = []
        self._practical_knowledge_audits: list[object] = []
        self._mind_audits: list[object] = []
        self._prospective_audits: list[object] = []
        self._cognitive_budget_audits: list[object] = []
        self._counterfactual_audits: list[object] = []
        self._communication_intent_audits: list[object] = []
        self._applied_identity_operation_ids: set[str] = set()
        self._applied_reflection_operation_ids: set[str] = set()
        self._semantic_belief_reader = semantic_belief_reader
        self._relationship_reader = relationship_reader
        self._subjective_state = subjective_state
        self._inbox = inbox_source if inbox_source is not None else EmptyInbox()
        self._invocation_ids = (
            invocation_id_source
            if invocation_id_source is not None
            else SequentialInvocationIds()
        )
        self._run_id = run_id
        self._cognition_trace_repository = (
            cognition_trace_repository
            if cognition_trace_repository is not None
            else NullCognitionTraceRepository()
        )
        self._cognition_trace_spec = (
            cognition_trace_spec
            if cognition_trace_spec is not None
            else CognitionTraceSpec()
        )
        self._scientific_evidence = scientific_evidence
        self._goal_revision_counters: dict[str, int] = {}
        self._status = AgentRuntimeStatus.CREATED
        self._internal_state = InternalAgentState(owner_id=agent.agent_id)
        self._emotional_state: AgentEmotionalState | None = None
        self._causal_world_model: object | None = None
        self._theory_of_mind: object | None = None
        self._reputation: object | None = None
        self._territorial_claims: object | None = None
        self._group_formation: object | None = None
        self._social_norms: object | None = None
        self._possession_legitimacy: object | None = None
        self._structured_commitments: object | None = None
        self._subjective_valuations: object | None = None
        self._scarcity_beliefs: object | None = None
        self._acceptance_memories: object | None = None
        self._social_conventions: object | None = None
        self._artifact_interpretations: object | None = None
        self._semantic_naming: object | None = None
        self._symbolic_language: object | None = None
        self._translation: object | None = None
        self._institution_concepts: object | None = None
        self._institutional_decay: object | None = None
        self._office_concepts: object | None = None
        self._organization_concepts: object | None = None
        self._organization_operations: object | None = None
        self._market_institutions: object | None = None
        self._emergent_prices: object | None = None
        self._credit_relationships: object | None = None
        self._accounting_ledger: object | None = None
        self._organization_agency: object | None = None
        self._formal_rules: object | None = None
        self._disputes: object | None = None
        self._evidence: object | None = None
        self._representation: object | None = None
        self._diplomacy: object | None = None
        self._organized_conflict: object | None = None
        self._borders: object | None = None
        self._migration_displacement: object | None = None
        self._collective_decisions: object | None = None
        self._mediation: object | None = None
        self._institutional_memory: object | None = None
        self._cultural_narratives: object | None = None
        self._developmental_knowledge: object | None = None
        self._mentorship: object | None = None
        self._cultural_features: object | None = None
        self._practical_knowledge: object | None = None
        self._cultural_restored = False
        self._cultural_fresh_channels = self._enabled_cultural_channels()
        self._competence: object | None = None
        self._recipe_beliefs: object | None = None
        self._advice: object | None = None
        self._identity_cursor: object | None = None
        self._reflection_cursor: object | None = None
        self._decision_journal: tuple[SubjectiveDecisionRecord, ...] | None = None
        self._remembered_decisions: tuple[RememberedDecision, ...] | None = None
        from agents.cognition.counterfactual import CounterfactualState

        self._counterfactual_state = CounterfactualState()
        self._reflection_capture: (
            tuple[
                str,
                str | None,
                str | None,
                DecisionOutcomeCode,
                tuple[tuple[AgentId, AgentId, int], ...],
            ]
            | None
        ) = None
        self._counterfactual_capture: object | None = None
        self._last_observation_key: tuple[int, int] | None = None
        self._processed_invocations: set[str] = set()
        self._pending: PendingRuntimeFinalization | None = None
        self._finalized_hashes: set[str] = set()

    @property
    def agent_id(self) -> AgentId:
        return self._agent.agent_id

    @property
    def agent(self) -> Agent:
        """Immutable agent identity used for this runtime."""
        return self._agent

    @property
    def status(self) -> AgentRuntimeStatus:
        return self._status

    @property
    def internal_state(self) -> InternalAgentState:
        return self._internal_state

    @property
    def emotional_state(self) -> AgentEmotionalState | None:
        """Prior-tick owner-scoped emotional carry (None when unset)."""
        return self._emotional_state

    def _commit_emotional_state(self, state: AgentEmotionalState | None) -> None:
        """Store post-stage emotional state for the next snapshot (N+1)."""
        if state is None:
            _LOG.debug(
                "emotional_state_commit_skipped",
                extra={
                    "runtime": {
                        "agent_id": self._agent.agent_id.value,
                        "emotional_state_present": False,
                        "kind_count": 0,
                    }
                },
            )
            return
        if type(state) is not AgentEmotionalState:
            raise TypeError("emotional_state must be AgentEmotionalState")
        if state.owner_id != self._agent.agent_id:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        self._emotional_state = state
        _LOG.debug(
            "emotional_state_committed",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "emotional_state_present": True,
                    "kind_count": len(state.intensities),
                    "tick": state.tick,
                    "max_intensity": state.max_intensity(),
                }
            },
        )

    def _commit_world_model(self, model: object | None, tick: int) -> None:
        """Store the tentative world model after a successful resolve."""
        owner = self._agent.agent_id.value
        if model is None:
            _LOG.debug(
                "world_model_commit_skipped owner_id=%s tick=%s world_model_present=%s",
                owner,
                tick,
                False,
            )
            return
        from agents.cognition.world_model import CausalWorldModel

        if type(model) is not CausalWorldModel:
            raise TypeError("causal_world_model must be CausalWorldModel")
        if model.owner_id != self._agent.agent_id:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner,
            )
        self._causal_world_model = model
        from agents.cognition.world_model import build_world_model_audit

        self._world_model_audits.append(build_world_model_audit(model))
        _LOG.debug(
            "world_model_committed owner_id=%s tick=%s world_model_present=%s",
            owner,
            tick,
            True,
        )

    def _commit_theory_of_mind(self, model: object | None, tick: int) -> None:
        """Store the tentative mind model after a successful resolve."""
        owner = self._agent.agent_id.value
        if model is None:
            _LOG.debug(
                "theory_of_mind_commit_skipped owner_id=%s tick=%s "
                "theory_of_mind_present=%s",
                owner,
                tick,
                False,
            )
            return
        from agents.cognition.theory_of_mind import TheoryOfMind

        if type(model) is not TheoryOfMind:
            raise TypeError("theory_of_mind must be TheoryOfMind")
        if model.owner_id != self._agent.agent_id:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner,
            )
        self._theory_of_mind = model
        from agents.cognition.theory_of_mind import build_mind_audit

        self._mind_audits.append(build_mind_audit(model))
        _LOG.debug(
            "theory_of_mind_committed owner_id=%s tick=%s theory_of_mind_present=%s",
            owner,
            tick,
            True,
        )

    def _commit_reputation(self, ledger: object | None, tick: int) -> None:
        """Store the owner's ledger after a successful enabled tick."""
        from agents.cognition.configuration import CognitionReputationMode
        from agents.cognition.reputation import ReputationLedger

        owner = self._agent.agent_id
        mode = getattr(self._loop, "_reputation_mode", CognitionReputationMode.DISABLED)
        mode_name = getattr(mode, "value", "disabled")
        if mode is not CognitionReputationMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionReputationMode.DETERMINISTIC:
                self._reputation = None
            _LOG.debug(
                "reputation_ledger_skipped owner_id=%s tick=%s mode=%s "
                "profile_count=%s",
                owner.value,
                tick,
                mode_name,
                0,
            )
            return
        if type(ledger) is not ReputationLedger:
            raise TypeError("reputation must be ReputationLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._reputation = ledger
        _LOG.debug(
            "reputation_ledger_carried owner_id=%s tick=%s mode=%s profile_count=%s",
            owner.value,
            tick,
            mode_name,
            len(ledger.profiles),
        )

    def _commit_territorial_claims(self, ledger: object | None, tick: int) -> None:
        """Store the owner's claim ledger after a successful enabled tick."""
        from agents.cognition.configuration import CognitionTerritorialClaimMode
        from agents.cognition.territorial import TerritorialClaimLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_territorial_claim_mode",
            CognitionTerritorialClaimMode.DISABLED,
        )
        mode_name = getattr(mode, "value", "disabled")
        if mode is not CognitionTerritorialClaimMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionTerritorialClaimMode.DETERMINISTIC:
                self._territorial_claims = None
            _LOG.debug(
                "territorial_ledger_skipped owner_id=%s tick=%s mode=%s head_count=%s",
                owner.value,
                tick,
                mode_name,
                0,
            )
            return
        if type(ledger) is not TerritorialClaimLedger:
            raise TypeError("territorial_claims must be TerritorialClaimLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._territorial_claims = ledger
        _LOG.debug(
            "territorial_ledger_carried owner_id=%s tick=%s mode=%s head_count=%s",
            owner.value,
            tick,
            mode_name,
            len(ledger.claims),
        )

    def _commit_group_formation(self, ledger: object | None, tick: int) -> None:
        """Store the owner's group ledger after a successful enabled tick."""
        from agents.cognition.configuration import CognitionGroupFormationMode
        from agents.cognition.group_formation import GroupLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_group_formation_mode",
            CognitionGroupFormationMode.DISABLED,
        )
        mode_name = getattr(mode, "value", "disabled")
        if mode is not CognitionGroupFormationMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionGroupFormationMode.DETERMINISTIC:
                self._group_formation = None
            belief_count = 0
            concept_count = 0
            _LOG.debug(
                "group_ledger_skipped owner_id=%s tick=%s mode=%s "
                "belief_count=%s concept_count=%s",
                owner.value,
                tick,
                mode_name,
                belief_count,
                concept_count,
            )
            return
        if type(ledger) is not GroupLedger:
            raise TypeError("group_formation must be GroupLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._group_formation = ledger
        _LOG.debug(
            "group_ledger_carried owner_id=%s tick=%s mode=%s "
            "belief_count=%s concept_count=%s",
            owner.value,
            tick,
            mode_name,
            len(ledger.beliefs),
            len(ledger.concepts),
        )

    def _commit_social_norms(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionSocialNormMode
        from agents.cognition.social_norms import NormLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop, "_social_norm_mode", CognitionSocialNormMode.DISABLED
        )
        if mode is not CognitionSocialNormMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionSocialNormMode.DETERMINISTIC:
                self._social_norms = None
            return
        if type(ledger) is not NormLedger:
            raise TypeError("social_norms must be NormLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._social_norms = ledger
        _LOG.debug(
            "social_norms_carried owner_id=%s belief_count=%s tick=%s",
            owner.value,
            len(ledger.beliefs),
            tick,
        )

    def _commit_possession_legitimacy(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.possession_legitimacy import PossessionLegitimacyLedger

        if ledger is None:
            return
        owner = self._agent.agent_id
        if type(ledger) is not PossessionLegitimacyLedger or ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._possession_legitimacy = ledger
        _LOG.debug(
            "possession_legitimacy_carried owner_id=%s support_count=%s tick=%s",
            owner.value,
            len(ledger.supports),
            tick,
        )

    def _link_commitment_traces(self, writes: Sequence[object]) -> None:
        from agents.cognition.structured_commitments import (
            StructuredCommitmentLedger,
            link_structured_commitment_traces,
        )

        ledger = self._structured_commitments
        if type(ledger) is not StructuredCommitmentLedger or not writes:
            return
        self._structured_commitments = link_structured_commitment_traces(
            ledger, tuple(writes)
        )

    def _commit_structured_commitments(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.structured_commitments import StructuredCommitmentLedger

        if ledger is None:
            return
        owner = self._agent.agent_id
        if type(ledger) is not StructuredCommitmentLedger or ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._structured_commitments = ledger
        _LOG.debug(
            "structured_commitments_carried owner_id=%s row_count=%s tick=%s",
            owner.value,
            len(ledger.interpretations),
            tick,
        )

    def _commit_subjective_valuations(
        self,
        valuations: object | None,
        scarcity: object | None,
        tick: int,
    ) -> None:
        from agents.cognition.scarcity_beliefs import ScarcityBeliefLedger
        from agents.cognition.subjective_value import SubjectiveValuationLedger

        if valuations is None and scarcity is None:
            return
        owner = self._agent.agent_id
        if (
            type(valuations) is not SubjectiveValuationLedger
            or type(scarcity) is not ScarcityBeliefLedger
            or valuations.owner_id != owner
            or scarcity.owner_id != owner
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._subjective_valuations = valuations
        self._scarcity_beliefs = scarcity
        _LOG.debug(
            "subjective_valuations_carried owner_id=%s kind_row_count=%s tick=%s",
            owner.value,
            len(valuations.kind_rows),
            tick,
        )

    def _commit_acceptance_memories(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.acceptance_memory import AcceptanceMemoryLedger

        if ledger is None:
            return
        owner = self._agent.agent_id
        if type(ledger) is not AcceptanceMemoryLedger or ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._acceptance_memories = ledger
        _LOG.debug(
            "acceptance_memories_carried owner_id=%s row_count=%s tick=%s",
            owner.value,
            len(ledger.rows),
            tick,
        )

    def _commit_social_conventions(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionSocialConventionMode
        from agents.cognition.social_conventions import ConventionLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_social_convention_mode",
            CognitionSocialConventionMode.DISABLED,
        )
        if mode is not CognitionSocialConventionMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionSocialConventionMode.DETERMINISTIC:
                self._social_conventions = None
            return
        if type(ledger) is not ConventionLedger:
            raise TypeError("social_conventions must be ConventionLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._social_conventions = ledger
        _LOG.debug(
            "social_conventions_carried owner_id=%s belief_count=%s tick=%s",
            owner.value,
            len(ledger.beliefs),
            tick,
        )

    def _commit_artifact_interpretations(
        self, ledger: object | None, tick: int
    ) -> None:
        from agents.cognition.artifacts import (
            ArtifactInterpretationLedger,
            ArtifactInterpretationMode,
        )

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_artifact_interpretation_mode",
            ArtifactInterpretationMode.DISABLED,
        )
        if mode is not ArtifactInterpretationMode.DETERMINISTIC or ledger is None:
            if mode is not ArtifactInterpretationMode.DETERMINISTIC:
                self._artifact_interpretations = None
            return
        if type(ledger) is not ArtifactInterpretationLedger:
            raise TypeError(
                "artifact_interpretations must be ArtifactInterpretationLedger"
            )
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._artifact_interpretations = ledger
        _LOG.debug(
            "artifact_interpretations_carried owner_id=%s entry_count=%s tick=%s",
            owner.value,
            len(ledger.interpretations),
            tick,
        )

    def _commit_symbolic_language(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionSymbolicLanguageMode
        from agents.cognition.symbolic_language import SymbolicLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_symbolic_language_mode",
            CognitionSymbolicLanguageMode.DISABLED,
        )
        if mode is not CognitionSymbolicLanguageMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionSymbolicLanguageMode.DETERMINISTIC:
                self._symbolic_language = None
            return
        if type(ledger) is not SymbolicLedger:
            raise TypeError("symbolic_language must be SymbolicLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._symbolic_language = ledger
        _LOG.debug(
            "symbolic_language_carried owner_id=%s composition_count=%s tick=%s",
            owner.value,
            len(ledger.compositions),
            tick,
        )

    def _commit_translation(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionTranslationMode
        from agents.cognition.translation import TranslationLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_translation_mode",
            CognitionTranslationMode.DISABLED,
        )
        if mode is not CognitionTranslationMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionTranslationMode.DETERMINISTIC:
                self._translation = None
            return
        if type(ledger) is not TranslationLedger:
            raise TypeError("translation must be TranslationLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._translation = ledger
        _LOG.debug(
            "translation_carried owner_id=%s mapping_count=%s tick=%s",
            owner.value,
            len(ledger.mappings),
            tick,
        )

    def _commit_institution_concepts(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionInstitutionConceptMode
        from agents.cognition.institution_concepts import InstitutionConceptLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_institution_concept_mode",
            CognitionInstitutionConceptMode.DISABLED,
        )
        if mode is not CognitionInstitutionConceptMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionInstitutionConceptMode.DETERMINISTIC:
                self._institution_concepts = None
            return
        if type(ledger) is not InstitutionConceptLedger:
            raise TypeError("institution_concepts must be InstitutionConceptLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._institution_concepts = ledger
        _LOG.debug(
            "institution_concepts_carried owner_id=%s concept_count=%s tick=%s",
            owner.value,
            len(ledger.concepts),
            tick,
        )

    def _preflight_institutional_decay_pair(self, result: object) -> None:
        from agents.cognition.configuration import (
            CognitionInstitutionalDecayMode,
        )
        from agents.cognition.institution_concepts import InstitutionConceptLedger
        from agents.cognition.institutional_decay import (
            InstitutionDecayLedger,
            require_owner_institution_decay,
        )

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_institutional_decay_mode",
            CognitionInstitutionalDecayMode.DISABLED,
        )
        decay = getattr(result, "institutional_decay", None)
        concepts = getattr(result, "institution_concepts", None)
        if mode is not CognitionInstitutionalDecayMode.DETERMINISTIC:
            if decay is not None:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=owner.value,
                )
            return
        if decay is None:
            return
        if type(decay) is not InstitutionDecayLedger:
            raise TypeError("institutional_decay must be InstitutionDecayLedger")
        require_owner_institution_decay(
            decay, owner, field_name="CognitiveLoopResult.institutional_decay"
        )
        if type(concepts) is not InstitutionConceptLedger:
            raise TypeError("institutional_decay requires institution_concepts")
        groups = {concept.group_key for concept in concepts.concepts}
        if any(binding.group_key not in groups for binding in decay.bindings):
            raise ValueError("institutional_decay binding group mismatch")

    def _commit_institutional_decay(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import (
            CognitionInstitutionalDecayMode,
        )
        from agents.cognition.institutional_decay import (
            InstitutionDecayLedger,
            require_owner_institution_decay,
        )

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_institutional_decay_mode",
            CognitionInstitutionalDecayMode.DISABLED,
        )
        if mode is not CognitionInstitutionalDecayMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionInstitutionalDecayMode.DETERMINISTIC:
                self._institutional_decay = None
            return
        if type(ledger) is not InstitutionDecayLedger:
            raise TypeError("institutional_decay must be InstitutionDecayLedger")
        require_owner_institution_decay(ledger, owner, field_name="institutional_decay")
        self._institutional_decay = ledger
        _LOG.debug(
            "institutional_decay_carried owner_id=%s pattern_count=%s "
            "sample_count=%s tick=%s",
            owner.value,
            len(ledger.bindings),
            len(ledger.samples),
            tick,
        )

    def _commit_office_concepts(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionOfficeSuccessionMode
        from agents.cognition.offices import OfficeConceptLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_office_succession_mode",
            CognitionOfficeSuccessionMode.DISABLED,
        )
        if mode is not CognitionOfficeSuccessionMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionOfficeSuccessionMode.DETERMINISTIC:
                self._office_concepts = None
            return
        if type(ledger) is not OfficeConceptLedger:
            raise TypeError("office_concepts must be OfficeConceptLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._office_concepts = ledger
        _LOG.debug(
            "office_concepts_carried owner_id=%s office_count=%s tick=%s",
            owner.value,
            len(ledger.concepts),
            tick,
        )

    def _commit_organization_concepts(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionOrganizationMode
        from agents.cognition.organization_concepts import OrganizationConceptLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_organization_concept_mode",
            CognitionOrganizationMode.DISABLED,
        )
        if mode is not CognitionOrganizationMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionOrganizationMode.DETERMINISTIC:
                self._organization_concepts = None
            return
        if type(ledger) is not OrganizationConceptLedger:
            raise TypeError("organization_concepts must be OrganizationConceptLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._organization_concepts = ledger
        _LOG.debug(
            "organization_concepts_carried owner_id=%s concept_count=%s tick=%s",
            owner.value,
            len(ledger.concepts),
            tick,
        )

    def _commit_organization_operations(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionOrganizationMode
        from agents.cognition.organization_operations import OrganizationOperationLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_organization_concept_mode",
            CognitionOrganizationMode.DISABLED,
        )
        if mode is not CognitionOrganizationMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionOrganizationMode.DETERMINISTIC:
                self._organization_operations = None
            return
        if type(ledger) is not OrganizationOperationLedger:
            raise TypeError(
                "organization_operations must be OrganizationOperationLedger"
            )
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._organization_operations = ledger
        _LOG.debug(
            "organization_operations_carried owner_id=%s concepts=%s tick=%s",
            owner.value,
            len(ledger.concepts),
            tick,
        )

    def _commit_market_institutions(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionMarketMode
        from agents.cognition.market_institutions import MarketInstitutionLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_market_institution_mode",
            CognitionMarketMode.DISABLED,
        )
        if mode is not CognitionMarketMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionMarketMode.DETERMINISTIC:
                if self._market_institutions is not None:
                    _LOG.warning(
                        "market_institution_checkpoint_cleared "
                        "reason_code=channel_disabled"
                    )
                self._market_institutions = None
            return
        if type(ledger) is not MarketInstitutionLedger:
            raise TypeError("market_institutions must be MarketInstitutionLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._market_institutions = ledger
        _LOG.debug(
            "market_institutions_carried venues=%s tick=%s",
            len(ledger.venues),
            tick,
        )

    def _commit_emergent_prices(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionPriceMode
        from agents.cognition.emergent_prices import EmergentPriceLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_price_expectation_mode",
            CognitionPriceMode.DISABLED,
        )
        if mode is not CognitionPriceMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionPriceMode.DETERMINISTIC:
                if self._emergent_prices is not None:
                    _LOG.warning(
                        "emergent_price_checkpoint_cleared reason_code=mode_disabled"
                    )
                self._emergent_prices = None
            return
        if type(ledger) is not EmergentPriceLedger:
            raise TypeError("emergent_prices must be EmergentPriceLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._emergent_prices = ledger
        _LOG.debug(
            "emergent_prices_carried rows=%s tick=%s",
            len(ledger.rows),
            tick,
        )

    def _commit_credit_relationships(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionCreditMode
        from agents.cognition.credit_relationships import (
            CreditRelationshipLedger,
        )

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_credit_relationship_mode",
            CognitionCreditMode.DISABLED,
        )
        if mode is not CognitionCreditMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionCreditMode.DETERMINISTIC:
                if self._credit_relationships is not None:
                    _LOG.warning(
                        "credit_relationship_checkpoint_cleared "
                        "reason_code=mode_disabled"
                    )
                self._credit_relationships = None
            return
        if type(ledger) is not CreditRelationshipLedger:
            raise TypeError("credit_relationships must be CreditRelationshipLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._credit_relationships = ledger
        _LOG.debug(
            "credit_relationships_carried rows=%s tick=%s",
            len(ledger.rows),
            tick,
        )

    def _commit_accounting_ledger(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.accounting_ledgers import AccountingLedger
        from agents.cognition.configuration import CognitionAccountingLedgerMode

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_accounting_ledger_mode",
            CognitionAccountingLedgerMode.DISABLED,
        )
        if mode is not CognitionAccountingLedgerMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionAccountingLedgerMode.DETERMINISTIC:
                if self._accounting_ledger is not None:
                    _LOG.warning(
                        "accounting_ledger_checkpoint_cleared reason_code=mode_disabled"
                    )
                self._accounting_ledger = None
            return
        if type(ledger) is not AccountingLedger:
            raise TypeError("accounting_ledger must be AccountingLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._accounting_ledger = ledger
        _LOG.debug(
            "accounting_ledger_carried entries=%s tick=%s",
            len(ledger.entries),
            tick,
        )

    def _commit_organization_agency(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionOrganizationMode
        from agents.cognition.organization_agency import OrganizationAgencyLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_organization_concept_mode",
            CognitionOrganizationMode.DISABLED,
        )
        if mode is not CognitionOrganizationMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionOrganizationMode.DETERMINISTIC:
                self._organization_agency = None
            return
        if type(ledger) is not OrganizationAgencyLedger:
            raise TypeError("organization_agency must be OrganizationAgencyLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._organization_agency = ledger
        _LOG.debug(
            "organization_agency_carried owner_id=%s concepts=%s tick=%s",
            owner.value,
            len(ledger.concepts),
            tick,
        )

    def _commit_formal_rules(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionFormalRuleMode
        from agents.cognition.formal_rules import FormalRuleLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_formal_rule_mode",
            CognitionFormalRuleMode.DISABLED,
        )
        if mode is not CognitionFormalRuleMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionFormalRuleMode.DETERMINISTIC:
                self._formal_rules = None
            return
        if type(ledger) is not FormalRuleLedger:
            raise TypeError("formal_rules must be FormalRuleLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._formal_rules = ledger
        _LOG.debug(
            "formal_rule_carried owner_id=%s rules=%s systems=%s tick=%s",
            owner.value,
            len(ledger.rules),
            len(ledger.systems),
            tick,
        )

    def _commit_disputes(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionDisputeMode
        from agents.cognition.legal_disputes import DisputeLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_dispute_mode",
            CognitionDisputeMode.DISABLED,
        )
        if mode is not CognitionDisputeMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionDisputeMode.DETERMINISTIC:
                self._disputes = None
                _LOG.debug("cognition_dispute_mode disabled")
            return
        if type(ledger) is not DisputeLedger:
            raise TypeError("disputes must be DisputeLedger")
        if ledger.owner_id != owner.value:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._disputes = ledger
        _LOG.debug(
            "dispute_ledger_carried owner_id=%s cases=%s tick=%s",
            owner.value,
            len(ledger.cases),
            tick,
        )

    def _commit_evidence(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionEvidenceMode
        from agents.cognition.evidence_testimony import EvidenceLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_evidence_mode",
            CognitionEvidenceMode.DISABLED,
        )
        if mode is not CognitionEvidenceMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionEvidenceMode.DETERMINISTIC:
                self._evidence = None
                _LOG.debug("cognition_evidence_mode disabled")
            return
        if type(ledger) is not EvidenceLedger:
            raise TypeError("evidence must be EvidenceLedger")
        if ledger.owner_id != owner.value:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._evidence = ledger
        _LOG.debug(
            "evidence_ledger_carried sources=%s items=%s tick=%s",
            len(ledger.sources),
            len(ledger.items),
            tick,
        )

    def _commit_representation(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionRepresentationMode
        from agents.cognition.delegation_representation import RepresentationLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_representation_mode",
            CognitionRepresentationMode.DISABLED,
        )
        if mode is not CognitionRepresentationMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionRepresentationMode.DETERMINISTIC:
                self._representation = None
                _LOG.debug("cognition_representation_mode disabled")
            return
        if type(ledger) is not RepresentationLedger:
            raise TypeError("representation must be RepresentationLedger")
        if ledger.owner_id != owner.value:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._representation = ledger
        _LOG.debug(
            "representation_ledger_carried mandates=%s positions=%s tick=%s",
            len(ledger.mandates),
            len(ledger.positions),
            tick,
        )

    def _commit_diplomacy(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionDiplomacyMode
        from agents.cognition.diplomacy import DiplomacyLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_diplomacy_mode",
            CognitionDiplomacyMode.DISABLED,
        )
        if mode is not CognitionDiplomacyMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionDiplomacyMode.DETERMINISTIC:
                self._diplomacy = None
                _LOG.debug("cognition_diplomacy_mode disabled")
            return
        if type(ledger) is not DiplomacyLedger:
            raise TypeError("diplomacy must be DiplomacyLedger")
        if ledger.owner_id != owner.value:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._diplomacy = ledger
        _LOG.debug(
            "diplomacy_ledger_carried relations=%s instruments=%s treaties=%s "
            "versions=%s recollections=%s tick=%s",
            len(ledger.relations),
            len(ledger.instruments),
            len(ledger.treaties),
            len(ledger.treaty_versions),
            len(ledger.treaty_recollections),
            tick,
        )

    def _commit_organized_conflict(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import (
            CognitionOrganizedConflictMode,
        )
        from agents.cognition.organized_conflict import ConflictLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_organized_conflict_mode",
            CognitionOrganizedConflictMode.DISABLED,
        )
        if mode is not CognitionOrganizedConflictMode.DETERMINISTIC:
            self._organized_conflict = None
            _LOG.debug("cognition_organized_conflict_mode disabled")
            return
        if ledger is None:
            _LOG.warning("organized_conflict_pending_ledger_missing tick=%s", tick)
            return
        if type(ledger) is not ConflictLedger:
            raise TypeError("organized_conflict must be ConflictLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._organized_conflict = ledger
        _LOG.debug(
            "organized_conflict_ledger_carried plans=%s observations=%s tick=%s",
            len(ledger.plans),
            len(ledger.observations),
            tick,
        )

    def _commit_borders(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.borders import BorderLedger
        from agents.cognition.configuration import CognitionBordersMode

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_borders_mode",
            CognitionBordersMode.DISABLED,
        )
        if mode is not CognitionBordersMode.DETERMINISTIC:
            self._borders = None
            _LOG.debug("cognition_borders_mode disabled")
            return
        if ledger is None:
            _LOG.warning("borders_pending_ledger_missing tick=%s", tick)
            return
        if type(ledger) is not BorderLedger:
            raise TypeError("borders must be BorderLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._borders = ledger
        _LOG.debug(
            "borders_ledger_carried domains=%s agreements=%s tick=%s",
            len(ledger.domains),
            len(ledger.agreements),
            tick,
        )

    def _commit_migration_displacement(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionMigrationDisplacementMode
        from agents.cognition.migration_displacement import (
            MigrationDisplacementLedger,
        )

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_migration_displacement_mode",
            CognitionMigrationDisplacementMode.DISABLED,
        )
        if mode is not CognitionMigrationDisplacementMode.DETERMINISTIC:
            self._migration_displacement = None
            _LOG.debug("cognition_migration_displacement_mode disabled")
            return
        if ledger is None:
            _LOG.warning("migration_displacement_pending_ledger_missing tick=%s", tick)
            return
        if type(ledger) is not MigrationDisplacementLedger:
            raise TypeError(
                "migration_displacement must be MigrationDisplacementLedger"
            )
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._migration_displacement = ledger
        _LOG.debug(
            "migration_displacement_ledger_carried intents=%s routes=%s causes=%s "
            "clusters=%s integrations=%s waves=%s tick=%s",
            len(ledger.intents),
            len(ledger.routes),
            len(ledger.causes),
            len(ledger.clusters),
            len(ledger.integrations),
            len(ledger.waves),
            tick,
        )

    def _commit_collective_decisions(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.collective_decisions import CollectiveDecisionLedger
        from agents.cognition.configuration import CognitionCollectiveDecisionMode

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_collective_decision_mode",
            CognitionCollectiveDecisionMode.DISABLED,
        )
        if mode is not CognitionCollectiveDecisionMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionCollectiveDecisionMode.DETERMINISTIC:
                self._collective_decisions = None
            return
        if type(ledger) is not CollectiveDecisionLedger:
            raise TypeError("collective_decisions must be CollectiveDecisionLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._collective_decisions = ledger
        _LOG.debug(
            "collective_decisions_carried owner_id=%s proposal_count=%s tick=%s",
            owner.value,
            len(ledger.proposals),
            tick,
        )

    def _commit_mediation(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionMediationMode
        from agents.cognition.mediation import MediationLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_mediation_mode",
            CognitionMediationMode.DISABLED,
        )
        if mode is not CognitionMediationMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionMediationMode.DETERMINISTIC:
                self._mediation = None
            return
        if type(ledger) is not MediationLedger:
            raise TypeError("mediation must be MediationLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._mediation = ledger
        _LOG.debug(
            "mediation_carried owner_id=%s case_count=%s tick=%s",
            owner.value,
            len(ledger.cases),
            tick,
        )

    def _commit_institutional_memory(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import (
            CognitionInstitutionalMemoryMode,
        )
        from agents.cognition.institutional_memory import InstitutionalMemoryLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_institutional_memory_mode",
            CognitionInstitutionalMemoryMode.DISABLED,
        )
        if mode is not CognitionInstitutionalMemoryMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionInstitutionalMemoryMode.DETERMINISTIC:
                self._institutional_memory = None
            return
        if type(ledger) is not InstitutionalMemoryLedger:
            raise TypeError("institutional_memory must be InstitutionalMemoryLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._institutional_memory = ledger
        _LOG.debug(
            "institutional_memory_carried owner_id=%s entry_count=%s use_count=%s "
            "tick=%s",
            owner.value,
            len(ledger.entries),
            len(ledger.uses),
            tick,
        )

    def _commit_semantic_naming(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionSemanticNamingMode
        from agents.cognition.semantic_naming import TerminologyLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_semantic_naming_mode",
            CognitionSemanticNamingMode.DISABLED,
        )
        if mode is CognitionSemanticNamingMode.DETERMINISTIC:
            self._cultural_fresh_channels.discard("terminology")
        if mode is not CognitionSemanticNamingMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionSemanticNamingMode.DETERMINISTIC:
                self._semantic_naming = None
            return
        if type(ledger) is not TerminologyLedger:
            raise TypeError("semantic_naming must be TerminologyLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._semantic_naming = ledger
        _LOG.debug(
            "semantic_naming_carried owner_id=%s binding_count=%s tick=%s",
            owner.value,
            len(ledger.bindings),
            tick,
        )

    def _commit_cultural_narratives(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionCulturalNarrativeMode
        from agents.cognition.cultural_narratives import NarrativeLedger

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_cultural_narrative_mode",
            CognitionCulturalNarrativeMode.DISABLED,
        )
        if mode is CognitionCulturalNarrativeMode.DETERMINISTIC:
            self._cultural_fresh_channels.discard("narratives")
        if mode is not CognitionCulturalNarrativeMode.DETERMINISTIC or ledger is None:
            if mode is not CognitionCulturalNarrativeMode.DETERMINISTIC:
                self._cultural_narratives = None
            return
        if type(ledger) is not NarrativeLedger:
            raise TypeError("cultural_narratives must be NarrativeLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._cultural_narratives = ledger
        _LOG.debug(
            "cultural_narratives_carried owner_id=%s variant_count=%s tick=%s",
            owner.value,
            len(ledger.variants),
            tick,
        )

    def _commit_developmental_knowledge(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.developmental_learning import DevelopmentalKnowledgeLedger

        owner = self._agent.agent_id
        channel = getattr(self._loop, "_developmental_learning_spec", None)
        if channel is None or ledger is None:
            if channel is None:
                self._developmental_knowledge = None
            return
        if type(ledger) is not DevelopmentalKnowledgeLedger:
            raise TypeError(
                "developmental_knowledge must be DevelopmentalKnowledgeLedger"
            )
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._developmental_knowledge = ledger
        from agents.cognition.developmental_learning import (
            DevelopmentalAcquisitionAudit,
        )

        pending_audits = getattr(self._loop, "_last_developmental_audits", ())
        for audit in pending_audits:
            if type(audit) is DevelopmentalAcquisitionAudit:
                self._developmental_audits.append(audit)
                _LOG.debug(
                    "developmental_audit_append owner_id=%s domain=%s source=%s "
                    "acquired=%s reason_code=%s",
                    owner.value,
                    audit.domain_id.value,
                    audit.source_id.value,
                    audit.acquired,
                    audit.reason_code,
                )
        self._loop._last_developmental_audits = ()
        _LOG.debug(
            "developmental_knowledge_carried owner_id=%s entry_count=%s tick=%s",
            owner.value,
            len(ledger.entries),
            tick,
        )

    def _commit_mentorship(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.mentorship import MentorshipLedger

        owner = self._agent.agent_id
        channel = getattr(self._loop, "_mentorship_spec", None)
        if channel is None or ledger is None:
            if channel is None:
                self._mentorship = None
            return
        if type(ledger) is not MentorshipLedger:
            _LOG.warning(
                "mentorship_checkpoint_shape_mismatch reason_code=%s",
                "invalid_type",
            )
            raise TypeError("mentorship must be MentorshipLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._mentorship = ledger
        from agents.cognition.mentorship import MentorshipAudit

        pending_audits = getattr(self._loop, "_last_mentorship_audits", ())
        for audit in pending_audits:
            if type(audit) is MentorshipAudit:
                self._mentorship_audits.append(audit)
                _LOG.debug(
                    "mentorship_audit_append owner_id=%s partner_id=%s "
                    "content_kind=%s hop_index=%s mutated=%s reason_code=%s",
                    owner.value,
                    audit.partner_agent_id.value,
                    audit.content_kind.value,
                    audit.hop_index,
                    audit.mutated,
                    audit.reason_code,
                )
        self._loop._last_mentorship_audits = ()
        _LOG.debug(
            "mentorship_commit owner_id=%s bond_count=%s lineage_count=%s tick=%s",
            owner.value,
            len(ledger.bonds),
            len(ledger.lineage),
            tick,
        )

    def _commit_cultural_features(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.cultural_features import CulturalFeatureLedger

        owner = self._agent.agent_id
        channel = getattr(self._loop, "_cultural_features_spec", None)
        if channel is not None:
            self._cultural_fresh_channels.discard("cultural_features")
        if channel is None or ledger is None:
            if channel is None:
                self._cultural_features = None
            return
        if type(ledger) is not CulturalFeatureLedger:
            _LOG.warning(
                "cultural_feature_checkpoint_shape_mismatch reason_code=%s",
                "invalid_type",
            )
            raise TypeError("cultural_features must be CulturalFeatureLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._cultural_features = ledger
        from agents.cognition.cultural_features import CulturalFeatureAudit

        pending_audits = getattr(self._loop, "_last_cultural_feature_audits", ())
        for audit in pending_audits:
            if type(audit) is CulturalFeatureAudit:
                self._cultural_feature_audits.append(audit)
        self._loop._last_cultural_feature_audits = ()
        _LOG.debug(
            "cultural_features_commit owner_id=%s belief_count=%s tick=%s",
            owner.value,
            len(ledger.beliefs),
            tick,
        )

    def _commit_practical_knowledge(self, ledger: object | None, tick: int) -> None:
        from agents.cognition.practical_knowledge import PracticalKnowledgeLedger

        owner = self._agent.agent_id
        channel = getattr(self._loop, "_knowledge_genealogy_spec", None)
        if channel is not None:
            self._cultural_fresh_channels.discard("practical_knowledge")
        if channel is None or ledger is None:
            if channel is None:
                self._practical_knowledge = None
            return
        if type(ledger) is not PracticalKnowledgeLedger:
            _LOG.warning(
                "practical_knowledge_checkpoint_shape_mismatch reason_code=%s",
                "invalid_type",
            )
            raise TypeError("practical_knowledge must be PracticalKnowledgeLedger")
        if ledger.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._practical_knowledge = ledger
        from agents.cognition.practical_knowledge import PracticalKnowledgeAudit

        pending_audits = getattr(self._loop, "_last_practical_knowledge_audits", ())
        for audit in pending_audits:
            if type(audit) is PracticalKnowledgeAudit:
                self._practical_knowledge_audits.append(audit)
        self._loop._last_practical_knowledge_audits = ()
        _LOG.debug(
            "practical_knowledge_commit owner_id=%s entry_count=%s tick=%s",
            owner.value,
            len(ledger.entries),
            tick,
        )

    def _commit_competence(self, model: object | None, tick: int) -> None:
        from agents.cognition.competence import CompetenceSelfModel
        from agents.cognition.configuration import CognitionSkillLearningMode

        owner = self._agent.agent_id
        mode = getattr(
            self._loop, "_skill_learning_mode", CognitionSkillLearningMode.DISABLED
        )
        if mode is not CognitionSkillLearningMode.DETERMINISTIC or model is None:
            if mode is not CognitionSkillLearningMode.DETERMINISTIC:
                self._competence = None
            return
        if type(model) is not CompetenceSelfModel:
            raise TypeError("competence_model must be CompetenceSelfModel")
        if model.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._competence = model
        _LOG.debug(
            "competence_model_carried owner_id=%s tick=%s",
            owner.value,
            tick,
        )

    def _commit_recipe_beliefs(self, beliefs: object | None, tick: int) -> None:
        from agents.cognition.production import (
            ProductionKnowledgeMode,
            RecipeBeliefSet,
        )

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_production_knowledge_mode",
            ProductionKnowledgeMode.DISABLED,
        )
        if mode is not ProductionKnowledgeMode.DETERMINISTIC or beliefs is None:
            if mode is not ProductionKnowledgeMode.DETERMINISTIC:
                self._recipe_beliefs = None
            return
        if type(beliefs) is not RecipeBeliefSet:
            raise TypeError("recipe_beliefs must be RecipeBeliefSet")
        if beliefs.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._recipe_beliefs = beliefs
        _LOG.debug(
            "recipe_beliefs_carried owner_id=%s tick=%s recipe_count=%s",
            owner.value,
            tick,
            len(beliefs.beliefs),
        )

    def _commit_advice(self, store: object | None, tick: int) -> None:
        from agents.cognition.configuration import CognitionTeachingInteractionMode
        from agents.cognition.teaching import AdviceStore

        owner = self._agent.agent_id
        mode = getattr(
            self._loop,
            "_teaching_mode",
            CognitionTeachingInteractionMode.DISABLED,
        )
        if mode is not CognitionTeachingInteractionMode.DETERMINISTIC or store is None:
            if mode is not CognitionTeachingInteractionMode.DETERMINISTIC:
                self._advice = None
            return
        if type(store) is not AdviceStore:
            raise TypeError("declarative_advice must be AdviceStore")
        if store.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        self._advice = store
        _LOG.debug(
            "declarative_advice_carried owner_id=%s tick=%s row_count=%s",
            owner.value,
            tick,
            len(store.rows),
        )

    def _commit_prospective_audit(self, tick: int) -> None:
        """Keep the in-run prospective audit when this tick produced one."""
        owner = self._agent.agent_id
        futures = getattr(self._loop, "_futures", None)
        reader = getattr(futures, "last_prospective_audit", None)
        audit = reader() if reader is not None else None
        if audit is None:
            return
        from agents.cognition.prospective import ProspectiveAudit

        if type(audit) is not ProspectiveAudit:
            raise TypeError("prospective audit must be ProspectiveAudit")
        if audit.owner_id != owner or audit.tick != tick:
            return
        self._prospective_audits.append(audit)
        _LOG.debug(
            "prospective_audit owner_id=%s tick=%s expanded_count=%s "
            "pruned_count=%s timeout_hit=%s",
            owner.value,
            tick,
            audit.expanded_count,
            audit.pruned_count,
            audit.timeout_hit,
        )

    def _commit_cognitive_budget_audit(self, tick: int) -> None:
        """Keep the in-run cognitive budget audit when this tick produced one."""
        owner = self._agent.agent_id
        reader = getattr(self._loop, "last_cognitive_budget_audit", None)
        audit = reader() if reader is not None else None
        if audit is None:
            return
        from agents.cognition.budget import CognitiveBudgetAudit

        if type(audit) is not CognitiveBudgetAudit:
            raise TypeError("cognitive budget audit must be CognitiveBudgetAudit")
        if audit.owner_id != owner or audit.tick != tick:
            return
        self._cognitive_budget_audits.append(audit)
        _LOG.debug(
            "cognitive_budget_audit_exported run_id=%s agent_id=%s tick=%s "
            "exhausted_count=%s",
            getattr(self._run_id, "value", ""),
            owner.value,
            tick,
            len(audit.exhausted_reasons),
        )

    def apply_goal_status_transitions(
        self,
        receipts: Sequence[GoalTransitionReceipt],
    ) -> tuple[GoalTransitionReceipt, ...]:
        """Apply owner-scoped objective receipts to live ``Agent.goals``.

        Deterministic order is ``(tick, goal_id.value)``. Foreign owners are
        skipped. Returns receipts that mutated local goals.
        """
        if isinstance(receipts, (set, frozenset)):
            raise TypeError("receipts must be ordered")
        owner = self._agent.agent_id
        owned = [
            item
            for item in receipts
            if type(item) is GoalTransitionReceipt and item.owner_id == owner
        ]
        owned.sort(key=lambda item: (item.tick, item.goal_id.value))
        if not owned:
            return ()
        by_id = {goal.goal_id: goal for goal in self._agent.goals}
        order = [goal.goal_id for goal in self._agent.goals]
        applied: list[GoalTransitionReceipt] = []
        for receipt in owned:
            existing = by_id.get(receipt.goal_id)
            if existing is None:
                _LOG.debug(
                    "goal_status_transition_skipped",
                    extra={
                        "runtime": {
                            "agent_id": owner.value,
                            "tick": receipt.tick,
                            "goal_id": receipt.goal_id.value,
                            "reason_code": receipt.reason_code.value,
                            "skip": "missing_goal",
                        }
                    },
                )
                continue
            updated = replace(existing, status=receipt.to_status)
            by_id[receipt.goal_id] = updated
            applied.append(receipt)
            _LOG.debug(
                "goal_status_transition_applied",
                extra={
                    "runtime": {
                        "agent_id": owner.value,
                        "tick": receipt.tick,
                        "goal_id": receipt.goal_id.value,
                        "from_status": receipt.from_status.value,
                        "to_status": receipt.to_status.value,
                        "reason_code": receipt.reason_code.value,
                    }
                },
            )
        if not applied:
            return ()
        self._agent = Agent(
            agent_id=self._agent.agent_id,
            name=self._agent.name,
            goals=tuple(by_id[goal_id] for goal_id in order),
            drives=self._agent.drives,
        )
        return tuple(applied)

    def apply_goal_transition_intents(
        self,
        intents: Sequence[GoalTransitionIntent],
    ) -> tuple[GoalTransitionReceipt, ...]:
        """Apply owner-scoped GoalBoard intents to live ``Agent.goals``.

        Upserts ``resulting_goal`` when present. Refuses subjective
        ``FAILED`` / ``SUSPENDED`` over already ``COMPLETED`` / ``ABANDONED``.
        Returns revision receipts mapped for scientific publish.
        """
        if isinstance(intents, (set, frozenset)):
            raise TypeError("intents must be ordered")
        owner = self._agent.agent_id
        owned = [
            item
            for item in intents
            if type(item) is GoalTransitionIntent and item.owner_id == owner
        ]
        owned.sort(key=lambda item: (item.tick, item.goal_id.value))
        if not owned:
            return ()
        by_id = {goal.goal_id: goal for goal in self._agent.goals}
        order = [goal.goal_id for goal in self._agent.goals]
        applied_receipts: list[GoalTransitionReceipt] = []
        for intent in owned:
            existing = by_id.get(intent.goal_id)
            if existing is not None and existing.status in (
                GoalStatus.COMPLETED,
                GoalStatus.ABANDONED,
            ):
                if intent.reason_code in (
                    GoalTransitionIntentReason.FAILED,
                    GoalTransitionIntentReason.SUSPENDED,
                ) or intent.to_status in (
                    GoalStatus.FAILED,
                    GoalStatus.SUSPENDED,
                ):
                    _LOG.debug(
                        "goal_transition_intent_skipped",
                        extra={
                            "runtime": {
                                "agent_id": owner.value,
                                "tick": intent.tick,
                                "goal_id": intent.goal_id.value,
                                "from_status": existing.status.value,
                                "to_status": intent.to_status.value,
                                "reason_code": intent.reason_code.value,
                                "skip": "terminal_precedence",
                            }
                        },
                    )
                    continue
            if intent.resulting_goal is not None:
                updated = intent.resulting_goal
            elif existing is not None:
                updated = replace(existing, status=intent.to_status)
            else:
                _LOG.debug(
                    "goal_transition_intent_skipped",
                    extra={
                        "runtime": {
                            "agent_id": owner.value,
                            "tick": intent.tick,
                            "goal_id": intent.goal_id.value,
                            "reason_code": intent.reason_code.value,
                            "skip": "missing_goal",
                        }
                    },
                )
                continue
            if intent.goal_id not in by_id:
                order.append(intent.goal_id)
            from_status = (
                existing.status if existing is not None else intent.from_status
            )
            by_id[intent.goal_id] = updated
            receipt = GoalTransitionReceipt(
                goal_id=intent.goal_id,
                owner_id=owner,
                outcome_kind=(
                    updated.outcome.kind
                    if updated.outcome is not None
                    else GoalOutcomeKind.ACHIEVE_CODE
                ),
                from_status=from_status,
                to_status=updated.status,
                tick=intent.tick,
                reason_code=_intent_reason_to_receipt_code(intent.reason_code),
            )
            applied_receipts.append(receipt)
            _LOG.debug(
                "goal_transition_intent_applied",
                extra={
                    "runtime": {
                        "agent_id": owner.value,
                        "tick": intent.tick,
                        "goal_id": intent.goal_id.value,
                        "from_status": from_status.value,
                        "to_status": updated.status.value,
                        "reason_code": intent.reason_code.value,
                    }
                },
            )
        if not applied_receipts:
            return ()
        self._agent = Agent(
            agent_id=self._agent.agent_id,
            name=self._agent.name,
            goals=tuple(by_id[goal_id] for goal_id in order),
            drives=self._agent.drives,
        )
        _LOG.info(
            "goal_transition_intents_committed",
            extra={
                "runtime": {
                    "agent_id": owner.value,
                    "tick": owned[0].tick,
                    "transition_count": len(applied_receipts),
                    "reason_codes": tuple(
                        item.reason_code.value for item in applied_receipts
                    ),
                    "goal_ids": tuple(item.goal_id.value for item in applied_receipts),
                }
            },
        )
        return tuple(applied_receipts)

    async def publish_goal_revisions(
        self,
        receipts: Sequence[GoalTransitionReceipt],
    ) -> None:
        """Append scientific goal revisions. Soft-skips when no repo is wired."""
        if not receipts:
            return
        if self._scientific_evidence is None:
            _LOG.debug(
                "goal_revision_publish_skipped",
                extra={
                    "runtime": {
                        "agent_id": self._agent.agent_id.value,
                        "receipt_count": len(receipts),
                        "reason_code": "no_scientific_evidence",
                    }
                },
            )
            return
        if self._run_id is None:
            _LOG.debug(
                "goal_revision_publish_skipped",
                extra={
                    "runtime": {
                        "agent_id": self._agent.agent_id.value,
                        "receipt_count": len(receipts),
                        "reason_code": "missing_run_id",
                    }
                },
            )
            return
        ordered = sorted(
            (item for item in receipts if type(item) is GoalTransitionReceipt),
            key=lambda item: (item.tick, item.goal_id.value),
        )
        for receipt in ordered:
            if receipt.owner_id != self._agent.agent_id:
                continue
            key = receipt.goal_id.value
            revision = self._goal_revision_counters.get(key, 0) + 1
            self._goal_revision_counters[key] = revision
            envelope = encode_goal_transition_receipt(receipt)
            record = GoalRevisionRecord(
                run_id=self._run_id.value,
                goal_id=receipt.goal_id.value,
                revision=revision,
                owner_id=receipt.owner_id.value,
                tick=receipt.tick,
                envelope=envelope,
            )
            try:
                await self._scientific_evidence.append_goal_revision(record)
            except Exception:
                _LOG.error(
                    "goal_revision_append_failed",
                    extra={
                        "runtime": {
                            "agent_id": self._agent.agent_id.value,
                            "goal_id": receipt.goal_id.value,
                            "tick": receipt.tick,
                            "revision": revision,
                            "reason_code": receipt.reason_code.value,
                        }
                    },
                )
                raise
            _LOG.debug(
                "goal_revision_appended",
                extra={
                    "runtime": {
                        "agent_id": self._agent.agent_id.value,
                        "goal_id": receipt.goal_id.value,
                        "tick": receipt.tick,
                        "revision": revision,
                        "reason_code": receipt.reason_code.value,
                        "hash_prefix": envelope.content_hash[:12],
                    }
                },
            )

    def start(self) -> None:
        self._reject_if_retired("start")
        """Transition CREATED → ACTIVE. Rejects repeats."""
        if self._status is AgentRuntimeStatus.ACTIVE:
            _LOG.warning(
                "runtime_start_rejected",
                extra={
                    "runtime": {
                        "code": AgentRuntimeErrorCode.ALREADY_STARTED.value,
                        "agent_id": self._agent.agent_id.value,
                        "status": self._status.value,
                    }
                },
            )
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.ALREADY_STARTED,
                agent_id=self._agent.agent_id.value,
            )
        if self._status is AgentRuntimeStatus.TERMINAL:
            _LOG.warning(
                "runtime_start_rejected",
                extra={
                    "runtime": {
                        "code": AgentRuntimeErrorCode.TERMINAL.value,
                        "agent_id": self._agent.agent_id.value,
                        "status": self._status.value,
                    }
                },
            )
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.TERMINAL,
                agent_id=self._agent.agent_id.value,
            )
        self._status = AgentRuntimeStatus.ACTIVE
        _LOG.info(
            "runtime_started",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "status": self._status.value,
                }
            },
        )

    def replace_translator(self, translator: RegistrationTranslator) -> None:
        """Replace the registration translator after mid-run population admit."""
        self._reject_if_retired("replace_translator")
        if type(translator) is not RegistrationTranslator:
            raise TypeError("translator must be RegistrationTranslator")
        self._translator = translator

    def observes_terminal(self, observation: Observation) -> bool:
        """Check the open tick's owner binding and death without reading stores."""
        if type(observation) is not Observation:
            raise TypeError("observation must be Observation")
        owner = self.agent_id
        tick = observation.tick
        if self._status is AgentRuntimeStatus.CREATED:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.NOT_STARTED, agent_id=owner.value, tick=tick
            )
        try:
            entity_id = self._translator.to_entity_id(owner)
        except KeyError:
            entity_id = None
        if observation.observer_id != entity_id:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP, agent_id=owner.value, tick=tick
            )
        if self._status is AgentRuntimeStatus.TERMINAL:
            return True
        if self._pending is not None:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.PENDING_EXISTS, agent_id=owner.value, tick=tick
            )
        key = (tick, observation.revision.value)
        if self._last_observation_key == key:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.DUPLICATE_OBSERVATION,
                agent_id=owner.value,
                tick=tick,
            )
        return _is_dead_self(observation)

    def finalize_observed_death(self, key: tuple[int, int]) -> None:
        """Record an already-screened death in the owner runtime."""
        if self._status is AgentRuntimeStatus.TERMINAL:
            return
        self._status = AgentRuntimeStatus.TERMINAL
        self._terminal_tick = key[0]
        self._last_observation_key = key
        _LOG.info(
            "runtime_terminal",
            extra={
                "runtime": {
                    "agent_id": self.agent_id.value,
                    "tick": key[0],
                    "status": self._status.value,
                    "reason": "dead_self",
                },
            },
        )

    def scheduled_reflection_interval_if_due(
        self, tick: int, directive: CognitiveFidelityDirective | None
    ) -> int | None:
        return self._loop.scheduled_reflection_interval_if_due(
            tick=tick,
            reflection_cursor=self._reflection_cursor,
            fidelity_directive=directive,
        )

    def reflection_allowed(self, directive: CognitiveFidelityDirective | None) -> bool:
        """Whether native reflection mode and fidelity admit this owner tick."""

        return self._loop.reflection_allowed(fidelity_directive=directive)

    async def prepare_observation(
        self,
        observation: Observation,
        *,
        token: TickToken,
        fidelity_directive: CognitiveFidelityDirective | None = None,
        routine_directive: RoutineDirective | None = None,
        reflection_allowed: bool = True,
    ) -> PreparedObservation | AgentStepResult:
        """Deliberate only. Does not mutate subjective or internal state."""
        if type(observation) is not Observation:
            raise TypeError("observation must be Observation")
        if type(token) is not TickToken:
            raise TypeError("token must be TickToken")
        if (
            fidelity_directive is not None
            and type(fidelity_directive) is not CognitiveFidelityDirective
        ):
            raise TypeError(
                "fidelity_directive must be CognitiveFidelityDirective or None"
            )
        if routine_directive is not None and (
            type(routine_directive) is not RoutineDirective
        ):
            raise TypeError("routine_directive must be RoutineDirective or None")
        if (
            routine_directive is not None
            and routine_directive.state.owner_id != self._agent.agent_id
        ):
            raise ValueError("routine_directive owner mismatch")
        if type(reflection_allowed) is not bool:
            raise TypeError("reflection_allowed must be bool")

        agent_id = self._agent.agent_id
        tick = observation.tick

        if self._status is AgentRuntimeStatus.CREATED:
            _LOG.warning(
                "runtime_process_rejected",
                extra={
                    "runtime": {
                        "code": AgentRuntimeErrorCode.NOT_STARTED.value,
                        "agent_id": agent_id.value,
                        "tick": tick,
                    }
                },
            )
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.NOT_STARTED,
                agent_id=agent_id.value,
                tick=tick,
            )

        if self._status is AgentRuntimeStatus.TERMINAL:
            _LOG.debug(
                "runtime_terminal_skip",
                extra={
                    "runtime": {
                        "agent_id": agent_id.value,
                        "tick": tick,
                        "status": self._status.value,
                    }
                },
            )
            return AgentStepResult(
                status=self._status,
                invocation_id=None,
                tick=tick,
                submission=None,
                loop_result=None,
                terminal=True,
            )

        if self._pending is not None:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.PENDING_EXISTS,
                agent_id=agent_id.value,
                tick=tick,
            )

        obs_key = (observation.tick, observation.revision.value)
        if self._last_observation_key == obs_key:
            _LOG.warning(
                "runtime_duplicate_observation",
                extra={
                    "runtime": {
                        "code": AgentRuntimeErrorCode.DUPLICATE_OBSERVATION.value,
                        "agent_id": agent_id.value,
                        "tick": tick,
                    }
                },
            )
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.DUPLICATE_OBSERVATION,
                agent_id=agent_id.value,
                tick=tick,
            )

        try:
            semantic_beliefs = (
                ()
                if self._semantic_belief_reader is None
                else self._semantic_belief_reader.snapshot()
            )
            relationships = (
                ()
                if self._relationship_reader is None
                else self._relationship_reader.snapshot()
            )
            perspective = build_perspective(
                agent_id=agent_id,
                observation=observation,
                translator=self._translator,
                memories=self._memory_reader.snapshot(),
                beliefs=self._belief_reader.snapshot(),
                inbox=self._inbox.envelopes_for(agent_id),
                semantic_beliefs=semantic_beliefs,
                relationships=relationships,
                snapshot_revision=self._internal_state.invocation_count,
                goals=self._agent.goals,
                drives=self._agent.drives,
                emotional_state=self._emotional_state,
                causal_world_model=self._causal_world_model,
                theory_of_mind=self._theory_of_mind,
                reputation=self._reputation,
                territorial_claims=self._territorial_claims,
                group_formation=self._group_formation,
                social_norms=self._social_norms,
                possession_legitimacy=self._possession_legitimacy,
                structured_commitments=self._structured_commitments,
                subjective_valuations=self._subjective_valuations,
                scarcity_beliefs=self._scarcity_beliefs,
                acceptance_memories=self._acceptance_memories,
                social_conventions=self._social_conventions,
                artifact_interpretations=self._artifact_interpretations,
                semantic_naming=self._semantic_naming,
                symbolic_language=self._symbolic_language,
                translation=self._translation,
                institution_concepts=self._institution_concepts,
                institutional_decay=self._institutional_decay,
                office_concepts=self._office_concepts,
                organization_concepts=self._organization_concepts,
                organization_operations=self._organization_operations,
                market_institutions=self._market_institutions,
                emergent_prices=self._emergent_prices,
                credit_relationships=self._credit_relationships,
                accounting_ledger=self._accounting_ledger,
                organization_agency=self._organization_agency,
                formal_rules=self._formal_rules,
                disputes=self._disputes,
                evidence=self._evidence,
                representation=self._representation,
                diplomacy=self._diplomacy,
                organized_conflict=self._organized_conflict,
                borders=self._borders,
                migration_displacement=self._migration_displacement,
                collective_decisions=self._collective_decisions,
                mediation=self._mediation,
                institutional_memory=self._institutional_memory,
                cultural_narratives=self._cultural_narratives,
                developmental_knowledge=self._developmental_knowledge,
                mentorship=self._mentorship,
                cultural_features=self._cultural_features,
                practical_knowledge=self._practical_knowledge,
                competence_model=self._competence,
                declarative_advice=self._advice,
                recipe_beliefs=self._recipe_beliefs,
            )
        except TypeError:
            raise
        except Exception:
            _LOG.error(
                "runtime_ownership_failed",
                extra={
                    "runtime": {
                        "code": AgentRuntimeErrorCode.OWNERSHIP.value,
                        "agent_id": agent_id.value,
                        "tick": tick,
                    }
                },
            )
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=agent_id.value,
                tick=tick,
            ) from None

        snapshot = perspective.to_snapshot()
        _LOG.debug(
            "runtime_snapshot_frozen",
            extra={
                "runtime": {
                    "agent_id": agent_id.value,
                    "tick": tick,
                    "snapshot_revision": snapshot.revision,
                    "memory_count": len(snapshot.memories),
                    "legacy_belief_count": len(snapshot.legacy_beliefs),
                    "semantic_belief_count": len(snapshot.semantic_beliefs),
                    "relationship_count": len(snapshot.relationships),
                    "goal_count": len(snapshot.goals),
                    "drive_count": (
                        0
                        if snapshot.drives is None
                        else len(snapshot.drives.dispositions)
                    ),
                    "inbox_count": len(snapshot.inbox),
                    "counterpart_count": (
                        0
                        if snapshot.social_identity is None
                        else len(snapshot.social_identity.counterparts)
                    ),
                }
            },
        )

        if _is_dead_self(observation):
            self.finalize_observed_death(obs_key)
            return AgentStepResult(
                status=self._status,
                invocation_id=None,
                tick=tick,
                submission=None,
                loop_result=None,
                terminal=True,
            )

        invocation_id = self._invocation_ids.next_id(agent_id=agent_id, tick=tick)
        require_stable_id("invocation_id", invocation_id)
        if invocation_id in self._processed_invocations:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.DUPLICATE_OBSERVATION,
                agent_id=agent_id.value,
                invocation_id=invocation_id,
                tick=tick,
            )

        _LOG.debug(
            "runtime_prepare_start",
            extra={
                "runtime": {
                    "agent_id": agent_id.value,
                    "tick": tick,
                    "invocation_id": invocation_id,
                    "status": self._status.value,
                }
            },
        )

        loop_input = CognitiveLoopInput(
            agent_id=agent_id,
            observation=observation,
            internal_state=self._internal_state,
            snapshot=snapshot,
            fidelity_directive=fidelity_directive,
            routine_directive=routine_directive,
            reflection_allowed=reflection_allowed,
        )
        capture_enabled = self._routed_trace_enabled and cognition_trace_sampled(
            self._cognition_trace_spec, tick
        )
        capture_ctx = (
            capture_scope(ModelSelectionPhase.PREPARE)
            if capture_enabled
            else nullcontext(None)
        )
        try:
            with capture_ctx as capture:
                guard = self._replay_integrity_guard
                if guard is not None:
                    with cast(Any, guard):
                        proposal = await self._loop.prepare(
                            loop_input,
                            invocation_id=invocation_id,
                            remembered_decisions=self._remembered_decisions or (),
                        )
                    if guard.failed:
                        _LOG.error(
                            "runtime_replay_integrity_failed agent_id=%s tick=%s",
                            agent_id.value,
                            tick,
                        )
                        raise AgentRuntimeError(
                            AgentRuntimeErrorCode.COGNITION_FAILED,
                            agent_id=agent_id.value,
                            invocation_id=invocation_id,
                            tick=tick,
                        )
                else:
                    proposal = await self._loop.prepare(
                        loop_input,
                        invocation_id=invocation_id,
                        remembered_decisions=self._remembered_decisions or (),
                    )
                state = getattr(self._loop, "counterfactual_state", None)
                if callable(state):
                    self._counterfactual_state = state()
        except CognitiveLoopError as exc:
            _LOG.error(
                "runtime_cognition_failed agent_id=%s tick=%s reason=%s "
                "component_kind=%s ordinal=%s",
                agent_id.value,
                tick,
                exc.failure.reason.value,
                exc.failure.component_kind.value,
                exc.failure.ordinal,
                extra={
                    "runtime": {
                        "code": AgentRuntimeErrorCode.COGNITION_FAILED.value,
                        "agent_id": agent_id.value,
                        "tick": tick,
                        "invocation_id": invocation_id,
                        "reason": exc.failure.reason.value,
                        "component_kind": exc.failure.component_kind.value,
                        "ordinal": exc.failure.ordinal,
                    }
                },
            )
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.COGNITION_FAILED,
                agent_id=agent_id.value,
                invocation_id=invocation_id,
                tick=tick,
            ) from None

        prepare_selections = () if capture is None else capture.snapshot()
        prepare_truncated = False if capture is None else capture.truncated
        prepared = PreparedObservation(
            observation_key=obs_key,
            tick=tick,
            invocation_id=invocation_id,
            token=token,
            proposal=proposal,
            prior_status=self._status,
            model_selections=prepare_selections,
            model_selections_truncated=prepare_truncated,
        )
        _LOG.debug(
            "runtime_prepare_complete",
            extra={
                "runtime": {
                    "agent_id": agent_id.value,
                    "tick": tick,
                    "invocation_id": invocation_id,
                    "boundary_count": len(proposal.boundary_records),
                    "status": "prepared",
                }
            },
        )
        return prepared

    async def bind_effective_command(
        self,
        prepared: PreparedObservation,
        *,
        effective_command: AgentCommand | None = None,
    ) -> PendingRuntimeFinalization:
        """Bind the effective command into a detached pending finalization."""
        self._reject_if_retired("bind_effective_command")
        if type(prepared) is not PreparedObservation:
            raise TypeError("prepared must be PreparedObservation")
        if self._pending is not None:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.PENDING_EXISTS,
                agent_id=self._agent.agent_id.value,
                invocation_id=prepared.invocation_id,
                tick=prepared.tick,
            )
        command = require_agent_command(
            prepared.proposal.proposed_command
            if effective_command is None
            else effective_command
        )
        capture_enabled = self._routed_trace_enabled and cognition_trace_sampled(
            self._cognition_trace_spec, prepared.tick
        )
        capture_ctx = (
            capture_scope(ModelSelectionPhase.COMPLETE)
            if capture_enabled
            else nullcontext(None)
        )
        try:
            with capture_ctx as capture:
                guard = self._replay_integrity_guard
                if guard is not None:
                    with cast(Any, guard):
                        loop_result = await self._loop.complete(
                            prepared.proposal,
                            effective_command=command,
                            reflection_cursor=self._reflection_cursor,
                            decision_journal=self._decision_journal,
                            command_override=effective_command is not None,
                        )
                    if guard.failed:
                        _LOG.error(
                            "runtime_replay_integrity_failed agent_id=%s tick=%s",
                            self._agent.agent_id.value,
                            prepared.tick,
                        )
                        raise AgentRuntimeError(
                            AgentRuntimeErrorCode.COGNITION_FAILED,
                            agent_id=self._agent.agent_id.value,
                            invocation_id=prepared.invocation_id,
                            tick=prepared.tick,
                        )
                else:
                    loop_result = await self._loop.complete(
                        prepared.proposal,
                        effective_command=command,
                        reflection_cursor=self._reflection_cursor,
                        decision_journal=self._decision_journal,
                        command_override=effective_command is not None,
                    )
            complete_selections = () if capture is None else capture.snapshot()
            complete_truncated = False if capture is None else capture.truncated
        except CognitiveLoopError as exc:
            complete_selections = () if capture is None else capture.snapshot()
            complete_truncated = False if capture is None else capture.truncated
            await self._soft_append_cognition_trace(
                tick=prepared.tick,
                invocation_id=prepared.invocation_id,
                loop_failure=exc.failure,
                loop_input=prepared.proposal.loop_input,
                command_kind=type(command).__name__.lower(),
                model_selections=(
                    tuple(prepared.model_selections) + complete_selections
                ),
                model_selections_truncated=(
                    prepared.model_selections_truncated or complete_truncated
                ),
            )
            _LOG.error(
                "runtime_cognition_failed",
                extra={
                    "runtime": {
                        "code": AgentRuntimeErrorCode.COGNITION_FAILED.value,
                        "agent_id": self._agent.agent_id.value,
                        "tick": prepared.tick,
                        "invocation_id": prepared.invocation_id,
                        "reason": exc.failure.reason.value,
                        "component_kind": exc.failure.component_kind.value,
                        "ordinal": exc.failure.ordinal,
                    }
                },
            )
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.COGNITION_FAILED,
                agent_id=self._agent.agent_id.value,
                invocation_id=prepared.invocation_id,
                tick=prepared.tick,
            ) from None

        observation = prepared.proposal.loop_input.observation
        intents = loop_result.memory_update_intents
        kind_counts = {
            "write_memory": 0,
            "write_belief": 0,
            "revise_semantic_belief": 0,
            "revise_relationship": 0,
        }
        for intent in intents:
            kind_counts[intent.kind.value] = kind_counts.get(intent.kind.value, 0) + 1
        _LOG.debug(
            "runtime_intent_counts",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "tick": prepared.tick,
                    "invocation_id": prepared.invocation_id,
                    "intent_counts": kind_counts,
                }
            },
        )
        _prevalidate_updates(
            self._agent.agent_id,
            intents,
            observation=observation,
        )
        subjective_batch = self._build_subjective_batch(
            agent_id=self._agent.agent_id,
            tick=prepared.tick,
            invocation_id=prepared.invocation_id,
            intents=intents,
            pending_accesses=loop_result.pending_accesses,
            pending_reconsolidation=loop_result.pending_reconsolidation,
            pending_semanticization=loop_result.pending_semanticization,
            offline_consolidation=loop_result.offline_consolidation,
            reflection=loop_result.reflection,
            identity_revisions=loop_result.identity_revisions,
        )
        # Loop-boundary modifiers (speech frames, intentional experiments) adjust
        # the command inside ``complete``; the bound submission must carry that
        # final command rather than the pre-loop effective command.
        command = require_agent_command(loop_result.command)
        submission = ActionSubmission(
            token=prepared.token,
            agent_id=self._agent.agent_id,
            command=command,
        )
        command_kind = type(command).__name__.lower()
        await self._soft_append_cognition_trace(
            tick=prepared.tick,
            invocation_id=prepared.invocation_id,
            loop_result=loop_result,
            loop_input=prepared.proposal.loop_input,
            command_kind=command_kind,
            final_confidence=loop_result.final_confidence,
            model_selections=(
                tuple(prepared.model_selections) + complete_selections
            ),
            model_selections_truncated=(
                prepared.model_selections_truncated or complete_truncated
            ),
        )
        scientific_candidate = getattr(loop_result, "scientific_model_ledger", None)
        if scientific_candidate is not None:
            from agents.cognition.scientific_model_binding import (
                bind_scientific_model_execution,
            )

            adjusted = bind_scientific_model_execution(
                scientific_candidate,
                command,
                tick=prepared.tick,
                observation=prepared.proposal.loop_input.observation,
            )
            if adjusted is not scientific_candidate:
                loop_result = replace(loop_result, scientific_model_ledger=adjusted)
        has_commons = (
            getattr(loop_result, "commons_governance_ledger", None) is not None
        )
        has_medical = getattr(loop_result, "medical_belief_ledger", None) is not None
        if has_commons:
            candidate_digest = _v7_candidate_digest(loop_result)
        else:
            candidate_digest = _candidate_digest(
                loop_result,
                v6=has_medical,
            )
        integrity = _pending_integrity_hash(
            invocation_id=prepared.invocation_id,
            tick=prepared.tick,
            command_kind=command_kind,
            next_status=prepared.prior_status.value,
            revision_hint=(
                0
                if subjective_batch is None
                else (subjective_batch.expected_revision or 0)
            ),
            candidate_digest=candidate_digest,
        )
        has_futures = any(
            record.component_kind is ComponentKind.FUTURES
            for record in loop_result.boundary_records
        )
        pending = PendingRuntimeFinalization(
            observation_key=prepared.observation_key,
            tick=prepared.tick,
            invocation_id=prepared.invocation_id,
            submission=submission,
            loop_result=loop_result,
            prior_status=prepared.prior_status,
            next_status=prepared.prior_status,
            next_internal_state=loop_result.internal_state,
            subjective_batch=subjective_batch,
            effective_command_kind=command_kind,
            integrity_hash=integrity,
            has_futures_boundary=has_futures,
        )
        self._pending = pending
        self._capture_reflection_facts(
            prepared.proposal.loop_input.observation,
            command,
            prepared.proposal.loop_input.snapshot,
        )
        self._capture_counterfactual_observation(
            prepared.proposal.loop_input.observation
        )
        _LOG.debug(
            "runtime_bind_complete",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "tick": prepared.tick,
                    "invocation_id": prepared.invocation_id,
                    "command_type": type(command).__name__,
                    "has_subjective_batch": subjective_batch is not None,
                    "status": "pending",
                }
            },
        )
        return pending

    async def _soft_append_cognition_trace(
        self,
        *,
        tick: int,
        invocation_id: str,
        loop_result: CognitiveLoopResult | None = None,
        loop_failure: object | None = None,
        loop_input: CognitiveLoopInput | None = None,
        command_kind: str | None = None,
        final_confidence: float | None = None,
        model_selections: Sequence[ModelSelectionReceipt] = (),
        model_selections_truncated: bool = False,
    ) -> None:
        """Best-effort cognition trace append; never affects bind outcomes."""
        if self._run_id is None:
            if self._cognition_trace_spec.enabled:
                _LOG.debug(
                    "cognition_trace_skipped",
                    extra={
                        "reason_code": "missing_run_id",
                        "agent_id": self._agent.agent_id.value,
                        "tick": tick,
                        "invocation_id": invocation_id,
                    },
                )
            return
        budget_reader = getattr(self._loop, "last_cognitive_budget_audit", None)
        budget_audit = budget_reader() if budget_reader is not None else None
        await maybe_append_cognition_trace(
            repository=self._cognition_trace_repository,
            spec=self._cognition_trace_spec,
            run_id=self._run_id,
            agent_id=self._agent.agent_id,
            tick=tick,
            invocation_id=invocation_id,
            loop_result=loop_result,
            loop_failure=loop_failure,
            loop_input=loop_input,
            command_kind=command_kind,
            final_confidence=final_confidence,
            budget_audit=budget_audit,
            model_selections=model_selections,
            model_selections_truncated=model_selections_truncated,
            routed=self._routed_trace_enabled,
        )

    def is_pending_finalized(self, pending: PendingRuntimeFinalization) -> bool:
        """Check whether this exact transition crossed the owner commit boundary."""
        return pending.integrity_hash in self._finalized_hashes

    async def finalize_pending(
        self, pending: PendingRuntimeFinalization
    ) -> AgentStepResult:
        """Apply a previously bound transition after objective commit."""
        self._reject_if_retired("finalize_pending")
        if type(pending) is not PendingRuntimeFinalization:
            raise TypeError("pending must be PendingRuntimeFinalization")
        agent_id = self._agent.agent_id
        if self.is_pending_finalized(pending):
            _LOG.warning(
                "runtime_finalize_idempotent",
                extra={
                    "runtime": {
                        "code": AgentRuntimeErrorCode.FINALIZE_IDEMPOTENT.value,
                        "agent_id": agent_id.value,
                        "tick": pending.tick,
                        "invocation_id": pending.invocation_id,
                    }
                },
            )
            return AgentStepResult(
                status=self._status,
                invocation_id=pending.invocation_id,
                tick=pending.tick,
                submission=pending.submission,
                loop_result=pending.loop_result,
                terminal=False,
            )
        if (
            self._pending is None
            or self._pending.integrity_hash != pending.integrity_hash
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.PENDING_MISMATCH
                if self._pending is not None
                else AgentRuntimeErrorCode.PENDING_MISSING,
                agent_id=agent_id.value,
                invocation_id=pending.invocation_id,
                tick=pending.tick,
            )

        await self._apply_pending_side_effects(pending)
        if self._counterfactual_capture_enabled():
            self._append_remembered_decision(pending)
        extra_goals = _consolidation_goal_intents(pending.loop_result)
        reflection_goals = _reflection_goal_intents(
            pending.loop_result, self._applied_reflection_operation_ids
        )
        intent_receipts = self.apply_goal_transition_intents(
            tuple(_goal_board_intents(pending.loop_result))
            + extra_goals
            + reflection_goals
        )
        await self.publish_goal_revisions(intent_receipts)
        self._commit_emotional_state(_emotional_state_from_result(pending.loop_result))
        self._commit_world_model(pending.loop_result.causal_world_model, pending.tick)
        self._commit_theory_of_mind(pending.loop_result.theory_of_mind, pending.tick)
        self._commit_reputation(pending.loop_result.reputation, pending.tick)
        self._commit_territorial_claims(
            getattr(pending.loop_result, "territorial_claims", None), pending.tick
        )
        self._commit_group_formation(
            getattr(pending.loop_result, "group_formation", None), pending.tick
        )
        self._commit_social_norms(
            getattr(pending.loop_result, "social_norms", None), pending.tick
        )
        self._commit_possession_legitimacy(
            getattr(pending.loop_result, "possession_legitimacy", None), pending.tick
        )
        self._commit_structured_commitments(
            getattr(pending.loop_result, "structured_commitments", None), pending.tick
        )
        self._commit_subjective_valuations(
            getattr(pending.loop_result, "subjective_valuations", None),
            getattr(pending.loop_result, "scarcity_beliefs", None),
            pending.tick,
        )
        self._commit_acceptance_memories(
            getattr(pending.loop_result, "acceptance_memories", None),
            pending.tick,
        )
        self._commit_social_conventions(
            getattr(pending.loop_result, "social_conventions", None), pending.tick
        )
        self._commit_artifact_interpretations(
            getattr(pending.loop_result, "artifact_interpretations", None), pending.tick
        )
        self._commit_semantic_naming(
            getattr(pending.loop_result, "semantic_naming", None), pending.tick
        )
        self._commit_symbolic_language(
            getattr(pending.loop_result, "symbolic_language", None), pending.tick
        )
        self._commit_translation(
            getattr(pending.loop_result, "translation", None), pending.tick
        )
        self._preflight_institutional_decay_pair(pending.loop_result)
        self._commit_institution_concepts(
            getattr(pending.loop_result, "institution_concepts", None), pending.tick
        )
        self._commit_institutional_decay(
            getattr(pending.loop_result, "institutional_decay", None), pending.tick
        )
        self._commit_office_concepts(
            getattr(pending.loop_result, "office_concepts", None), pending.tick
        )
        self._commit_organization_concepts(
            getattr(pending.loop_result, "organization_concepts", None), pending.tick
        )
        self._commit_organization_operations(
            getattr(pending.loop_result, "organization_operations", None),
            pending.tick,
        )
        self._commit_market_institutions(
            getattr(pending.loop_result, "market_institutions", None),
            pending.tick,
        )
        self._commit_emergent_prices(
            getattr(pending.loop_result, "emergent_prices", None),
            pending.tick,
        )
        self._commit_credit_relationships(
            getattr(pending.loop_result, "credit_relationships", None),
            pending.tick,
        )
        self._commit_accounting_ledger(
            getattr(pending.loop_result, "accounting_ledger", None),
            pending.tick,
        )
        self._commit_organization_agency(
            getattr(pending.loop_result, "organization_agency", None),
            pending.tick,
        )
        self._commit_formal_rules(
            getattr(pending.loop_result, "formal_rules", None),
            pending.tick,
        )
        self._commit_disputes(
            getattr(pending.loop_result, "disputes", None),
            pending.tick,
        )
        self._commit_evidence(
            getattr(pending.loop_result, "evidence", None),
            pending.tick,
        )
        self._commit_representation(
            getattr(pending.loop_result, "representation", None),
            pending.tick,
        )
        self._commit_diplomacy(
            getattr(pending.loop_result, "diplomacy", None),
            pending.tick,
        )
        self._commit_organized_conflict(
            getattr(pending.loop_result, "organized_conflict", None),
            pending.tick,
        )
        self._commit_borders(
            getattr(pending.loop_result, "borders", None),
            pending.tick,
        )
        self._commit_migration_displacement(
            getattr(pending.loop_result, "migration_displacement", None),
            pending.tick,
        )
        self._commit_collective_decisions(
            getattr(pending.loop_result, "collective_decisions", None), pending.tick
        )
        self._commit_mediation(
            getattr(pending.loop_result, "mediation", None), pending.tick
        )
        self._commit_institutional_memory(
            getattr(pending.loop_result, "institutional_memory", None), pending.tick
        )
        self._commit_cultural_narratives(
            getattr(pending.loop_result, "cultural_narratives", None), pending.tick
        )
        self._commit_developmental_knowledge(
            getattr(pending.loop_result, "developmental_knowledge", None), pending.tick
        )
        self._commit_mentorship(
            getattr(pending.loop_result, "mentorship", None), pending.tick
        )
        self._commit_cultural_features(
            getattr(pending.loop_result, "cultural_features", None), pending.tick
        )
        self._commit_practical_knowledge(
            getattr(pending.loop_result, "practical_knowledge", None), pending.tick
        )
        self._commit_competence(
            getattr(pending.loop_result, "competence_model", None), pending.tick
        )
        self._commit_recipe_beliefs(
            getattr(pending.loop_result, "recipe_beliefs", None), pending.tick
        )
        self._commit_advice(
            getattr(pending.loop_result, "declarative_advice", None), pending.tick
        )
        self._commit_communication_intent(pending.loop_result, pending.tick)
        self._commit_prospective_audit(pending.tick)
        self._commit_cognitive_budget_audit(pending.tick)
        self._commit_counterfactual_audit(pending.tick)
        self._apply_reflection_journal(pending.tick)
        self._record_reflection_application(pending)
        experiment_candidate = getattr(pending.loop_result, "experiment_ledger", None)
        replication_candidate = getattr(pending.loop_result, "replication_ledger", None)
        if replication_candidate is not None:
            from dataclasses import replace as _dc_replace

            from agents.cognition.replication import (
                ReplicationAttemptState,
            )
            from world.actions import Experiment, Talk, Tell

            effective = pending.submission.command
            original = pending.loop_result.command
            if type(original) is Experiment and (
                type(effective) is not Experiment
                or getattr(effective, "hypothesis_id", "")
                != getattr(original, "hypothesis_id", "")
            ):
                dropped = {
                    row.hypothesis_id
                    for row in replication_candidate.attempts
                    if row.state is ReplicationAttemptState.PROPOSED
                    and row.submission_tick == pending.tick
                }
                if dropped:
                    replication_candidate = _dc_replace(
                        replication_candidate,
                        attempts=tuple(
                            row
                            for row in replication_candidate.attempts
                            if not (
                                row.state is ReplicationAttemptState.PROPOSED
                                and row.submission_tick == pending.tick
                            )
                        ),
                    )
                    if experiment_candidate is not None:
                        experiment_candidate = _dc_replace(
                            experiment_candidate,
                            hypotheses=tuple(
                                row
                                for row in experiment_candidate.hypotheses
                                if row.hypothesis_id not in dropped
                            ),
                        )
            if type(effective) in (Talk, Tell):
                from typing import cast as _cast2

                from agents.cognition.replication_codec import (
                    decode_replication_message,
                )
                from agents.cognition.replication_communication import (
                    mark_replication_attempt,
                )

                content = getattr(
                    getattr(effective, "utterance", None), "content", None
                )
                document = decode_replication_message(getattr(content, "relations", ()))
                if document is not None:
                    replication_candidate, _reason = mark_replication_attempt(
                        replication_candidate,
                        document,
                        recipient_entity_id=_cast2(Talk, effective).recipient_id.value,
                        tick=pending.tick,
                    )
        if experiment_candidate is not None:
            self._loop.restore_experiment_ledger(
                experiment_candidate, self._agent.agent_id
            )
        if replication_candidate is not None:
            self._loop.restore_replication_ledger(
                replication_candidate, self._agent.agent_id
            )
        measurement_candidate = getattr(pending.loop_result, "measurement_ledger", None)
        if measurement_candidate is not None:
            self._loop.restore_measurement_ledger(
                measurement_candidate, self._agent.agent_id
            )
        scientific_model_candidate = getattr(
            pending.loop_result, "scientific_model_ledger", None
        )
        if scientific_model_candidate is not None:
            self._loop.restore_scientific_model_ledger(
                scientific_model_candidate, self._agent.agent_id
            )
        competing_theory_candidate = getattr(
            pending.loop_result, "competing_theory_ledger", None
        )
        if competing_theory_candidate is not None:
            self._loop.restore_competing_theory_ledger(
                competing_theory_candidate, self._agent.agent_id
            )
        medical_candidate = getattr(pending.loop_result, "medical_belief_ledger", None)
        if medical_candidate is not None:
            self._loop.restore_medical_belief_ledger(
                medical_candidate, self._agent.agent_id
            )
        commons_candidate = getattr(
            pending.loop_result, "commons_governance_ledger", None
        )
        if commons_candidate is not None:
            self._loop.restore_commons_governance_ledger(
                commons_candidate, self._agent.agent_id
            )
        self._internal_state = pending.next_internal_state
        self._last_observation_key = pending.observation_key
        self._processed_invocations.add(pending.invocation_id)
        self._finalized_hashes.add(pending.integrity_hash)
        self._pending = None
        emotion = self._emotional_state
        _LOG.info(
            "runtime_finalize_complete",
            extra={
                "runtime": {
                    "agent_id": agent_id.value,
                    "tick": pending.tick,
                    "invocation_id": pending.invocation_id,
                    "status": self._status.value,
                    "memory_update_count": len(
                        pending.loop_result.memory_update_intents
                    ),
                    "goal_transition_count": len(intent_receipts),
                    "emotional_state_present": emotion is not None,
                    "emotional_kind_count": (
                        0 if emotion is None else len(emotion.intensities)
                    ),
                }
            },
        )
        return AgentStepResult(
            status=self._status,
            invocation_id=pending.invocation_id,
            tick=pending.tick,
            submission=pending.submission,
            loop_result=pending.loop_result,
            terminal=False,
        )

    def _counterfactual_capture_enabled(self) -> bool:
        from agents.cognition.configuration import CognitionCounterfactualMode

        mode = getattr(self._loop, "_counterfactual_mode", None)
        return mode is CognitionCounterfactualMode.DETERMINISTIC or (
            mode is CognitionCounterfactualMode.LLM_ASSISTED
        )

    def _capture_counterfactual_observation(self, observation: Observation) -> None:
        """Hold the subjective observation until a successful finalize."""

        if not self._counterfactual_capture_enabled():
            self._counterfactual_capture = None
            return
        self._counterfactual_capture = observation

    def _append_remembered_decision(self, pending: PendingRuntimeFinalization) -> None:
        """Append one remembered decision after this tick's traces commit."""

        from agents.cognition.configuration import CognitionCounterfactualMode
        from agents.cognition.counterfactual import (
            CounterfactualPolicy,
            RememberedDecision,
            communication_counterpart,
            decision_id_for,
            default_counterfactual_policy,
            direct_observation_memory_id,
            trim_remembered_decisions,
        )
        from agents.cognition.reflection import classify_subjective_outcome
        from agents.models import GoalStatus
        from memory.models import MemorySourceKind

        mode = getattr(self._loop, "_counterfactual_mode", None)
        if mode is not CognitionCounterfactualMode.DETERMINISTIC and mode is not (
            CognitionCounterfactualMode.LLM_ASSISTED
        ):
            _LOG.warning("remembered_decision_skipped reason_code=disabled")
            return
        observation = self._counterfactual_capture
        self._counterfactual_capture = None
        if type(observation) is not Observation:
            return
        command = pending.submission.command
        command_kind = agent_command_tag(command)
        owner_entity = observation.observer_id.value
        successes = 0
        failures = 0
        for occurrence in observation.occurrences:
            if occurrence.actor_id != observation.observer_id:
                continue
            if occurrence.audience_role is not ObservationAudienceRole.ACTOR:
                continue
            if occurrence.success is True:
                successes += 1
            elif occurrence.success is False:
                failures += 1
        outcome = classify_subjective_outcome(
            perceived_success=successes > 0,
            owner_failure_count=failures,
            place_changed=False,
        )
        body = observation.self_body
        place_id = None
        if body is not None and body.location_id is not None:
            place_id = body.location_id.value
        counterpart_id = None
        if command_kind == "help":
            target = getattr(command, "target_id", None)
            if target is not None:
                counterpart_id = target.value
        elif command_kind == "wait":
            counterpart_id = communication_counterpart(
                observation.occurrences, owner_entity
            )
        traces: list[object] = []
        if pending.subjective_batch is not None:
            traces.extend(pending.subjective_batch.memory_writes)
        else:
            for intent in pending.loop_result.memory_update_intents:
                if (
                    intent.kind is MemoryUpdateKind.WRITE_MEMORY
                    and intent.memory is not None
                    and intent.memory.provenance.kind
                    is MemorySourceKind.DIRECT_OBSERVATION
                ):
                    traces.append(intent.memory)
        memory_id = direct_observation_memory_id(traces, command_kind)
        goal_ids = tuple(
            goal.goal_id.value
            for goal in self._agent.goals
            if goal.status is GoalStatus.ACTIVE
        )
        policy = getattr(self._loop, "_counterfactual_policy", None)
        if type(policy) is not CounterfactualPolicy:
            policy = default_counterfactual_policy(
                allow_provider=mode is CognitionCounterfactualMode.LLM_ASSISTED
            )
        decision_id = decision_id_for(
            owner_id=self._agent.agent_id,
            tick=pending.tick,
            command_kind=command_kind,
            outcome_code=outcome,
            place_id=place_id,
            counterpart_id=counterpart_id,
            memory_id=memory_id,
            goal_ids=goal_ids,
        )
        decision = RememberedDecision(
            decision_id=decision_id,
            owner_id=self._agent.agent_id,
            tick=pending.tick,
            command_kind=command_kind,
            outcome_code=outcome,
            place_id=place_id,
            counterpart_id=counterpart_id,
            memory_id=memory_id,
            goal_ids=goal_ids,
        )
        current = self._remembered_decisions
        store = None if current is None else tuple(current)
        self._remembered_decisions = trim_remembered_decisions(
            store, decision, max_decisions=policy.max_decisions
        )
        _LOG.debug(
            "remembered_decision_appended owner_id=%s tick=%s command_kind=%s "
            "outcome_code=%s decision_count=%s",
            self._agent.agent_id.value,
            pending.tick,
            command_kind,
            outcome.value,
            len(self._remembered_decisions),
        )

    def _capture_reflection_facts(
        self, observation: Observation, command: object, snapshot: object | None
    ) -> None:
        """Remember self-visible command facts until a successful finalize."""

        from agents.cognition.configuration import CognitionReflectionMode

        mode = getattr(self._loop, "_reflection_mode", None)
        if mode is not CognitionReflectionMode.DETERMINISTIC and mode is not (
            CognitionReflectionMode.LLM_ASSISTED
        ):
            self._reflection_capture = None
            return
        day_phase = (
            None if observation.day_phase is None else observation.day_phase.value
        )
        place_id = None
        body = observation.self_body
        if body is not None and body.location_id is not None:
            place_id = body.location_id.value
        owner_entity = observation.observer_id
        successes = 0
        failures = 0
        for occurrence in observation.occurrences:
            if occurrence.actor_id != owner_entity:
                continue
            if occurrence.success is True:
                successes += 1
            elif occurrence.success is False:
                failures += 1
        from agents.cognition.reflection import classify_subjective_outcome

        previous = classify_subjective_outcome(
            perceived_success=successes > 0,
            owner_failure_count=failures,
            place_changed=False,
        )
        from social.relationships import DirectedRelationshipProfile

        pairs: tuple[tuple[AgentId, AgentId, int], ...] = ()
        relationships = getattr(snapshot, "relationships", ())
        if relationships:
            collected = []
            for profile in relationships:
                if type(profile) is not DirectedRelationshipProfile:
                    continue
                if profile.source_id != self._agent.agent_id:
                    continue
                collected.append(
                    (profile.source_id, profile.target_id, profile.revision_ordinal)
                )
            pairs = tuple(collected)
        self._reflection_capture = (
            type(command).__name__,
            day_phase,
            place_id,
            previous,
            pairs,
        )

    def _apply_reflection_journal(self, tick: int) -> None:
        """Append one decision record after a successful enabled finalize."""

        from agents.cognition.configuration import CognitionReflectionMode
        from agents.cognition.reflection import (
            ReflectionCursor,
            ReflectionPolicy,
            advance_decision_journal,
            remember_relationship_ordinals,
        )

        mode = getattr(self._loop, "_reflection_mode", None)
        capture = self._reflection_capture
        self._reflection_capture = None
        if capture is None:
            return
        if mode is not CognitionReflectionMode.DETERMINISTIC and mode is not (
            CognitionReflectionMode.LLM_ASSISTED
        ):
            return
        policy = getattr(self._loop, "_reflection_policy", None)
        if type(policy) is not ReflectionPolicy:
            policy = ReflectionPolicy(
                allow_provider=mode is CognitionReflectionMode.LLM_ASSISTED
            )
        cursor = self._reflection_cursor
        if type(cursor) is not ReflectionCursor:
            cursor = ReflectionCursor(owner_id=self._agent.agent_id)
        journal = self._decision_journal
        if journal is None:
            journal = ()
        command_kind, day_phase, place_id, previous, pairs = capture
        cursor = remember_relationship_ordinals(cursor, pairs)
        cursor, records = advance_decision_journal(
            cursor=cursor,
            journal=journal,
            policy=policy,
            tick=tick,
            command_kind=command_kind,
            day_phase=day_phase,
            place_id=place_id,
            previous_outcome=previous if journal else None,
        )
        self._reflection_cursor = cursor
        self._decision_journal = records

    def abort_pending(self, pending: PendingRuntimeFinalization) -> None:
        """Discard an uncommitted pending transition without applying it."""
        if type(pending) is not PendingRuntimeFinalization:
            raise TypeError("pending must be PendingRuntimeFinalization")
        if self._pending is None:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.PENDING_MISSING,
                agent_id=self._agent.agent_id.value,
                invocation_id=pending.invocation_id,
                tick=pending.tick,
            )
        if self._pending.integrity_hash != pending.integrity_hash:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.PENDING_MISMATCH,
                agent_id=self._agent.agent_id.value,
                invocation_id=pending.invocation_id,
                tick=pending.tick,
            )
        self._pending = None
        self._reflection_capture = None
        self._counterfactual_capture = None
        _LOG.warning(
            "runtime_pending_aborted",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "tick": pending.tick,
                    "invocation_id": pending.invocation_id,
                    "status": "aborted",
                }
            },
        )

    def restore_pending_from_command(
        self, command: object
    ) -> PendingRuntimeFinalization:
        """Install a recovered pending transition without cognition/provider calls."""
        from simulation.run_control import FinalizationCommand

        if type(command) is not FinalizationCommand:
            raise TypeError("command must be FinalizationCommand")
        if command.agent_id != self._agent.agent_id:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
                invocation_id=command.invocation_id,
                tick=command.tick,
            )
        from simulation.run_control import (
            FINALIZATION_COMMAND_CODEC_VERSION_V6,
            FINALIZATION_COMMAND_CODEC_VERSION_V7,
        )

        if command.codec_version == FINALIZATION_COMMAND_CODEC_VERSION_V7:
            from agents.cognition.commons_governance import CommonsLedger

            commons = command.commons_governance_ledger
            medical = command.medical_belief_ledger
            if (
                type(commons) is not CommonsLedger
                or commons.owner_id != self._agent.agent_id
                or commons.last_processed_tick != command.tick
                or command.observation_key[0] != command.tick
            ):
                _LOG.warning(
                    "runtime_restore_pending_rejected reason=%s",
                    "commons_candidate_mismatch",
                )
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.RECOVERY_CORRUPT,
                    agent_id=self._agent.agent_id.value,
                    invocation_id=command.invocation_id,
                    tick=command.tick,
                )
            if medical is not None:
                from agents.cognition.medical_beliefs import MedicalBeliefLedger

                if (
                    type(medical) is not MedicalBeliefLedger
                    or medical.owner_id != self._agent.agent_id
                    or medical.last_processed_tick != command.tick
                ):
                    _LOG.warning(
                        "runtime_restore_pending_rejected reason=%s",
                        "medical_candidate_mismatch",
                    )
                    raise AgentRuntimeError(
                        AgentRuntimeErrorCode.RECOVERY_CORRUPT,
                        agent_id=self._agent.agent_id.value,
                        invocation_id=command.invocation_id,
                        tick=command.tick,
                    )
            candidate_digest = _v7_candidate_digest(command)
            revision_hint = (
                0
                if command.subjective_batch is None
                else (command.subjective_batch.expected_revision or 0)
            )
            expected = _pending_integrity_hash(
                invocation_id=command.invocation_id,
                tick=command.tick,
                command_kind=command.effective_command_kind,
                next_status=command.prior_status.value,
                revision_hint=revision_hint,
                candidate_digest=candidate_digest,
            )
            if expected != command.integrity_hash:
                _LOG.warning(
                    "runtime_restore_pending_rejected reason=%s",
                    "commons_candidate_digest",
                )
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.RECOVERY_CORRUPT,
                    agent_id=self._agent.agent_id.value,
                    invocation_id=command.invocation_id,
                    tick=command.tick,
                )
        elif command.codec_version == FINALIZATION_COMMAND_CODEC_VERSION_V6:
            from agents.cognition.medical_beliefs import MedicalBeliefLedger

            ledger = command.medical_belief_ledger
            if (
                type(ledger) is not MedicalBeliefLedger
                or ledger.owner_id != self._agent.agent_id
                or ledger.last_processed_tick != command.tick
                or command.observation_key[0] != command.tick
            ):
                _LOG.warning(
                    "runtime_restore_pending_rejected reason=%s",
                    "medical_candidate_mismatch",
                )
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.RECOVERY_CORRUPT,
                    agent_id=self._agent.agent_id.value,
                    invocation_id=command.invocation_id,
                    tick=command.tick,
                )
            candidate_digest = _v6_candidate_digest(command)
            revision_hint = (
                0
                if command.subjective_batch is None
                else (command.subjective_batch.expected_revision or 0)
            )
            expected = _pending_integrity_hash(
                invocation_id=command.invocation_id,
                tick=command.tick,
                command_kind=command.effective_command_kind,
                next_status=command.prior_status.value,
                revision_hint=revision_hint,
                candidate_digest=candidate_digest,
            )
            if expected != command.integrity_hash:
                _LOG.warning(
                    "runtime_restore_pending_rejected reason=%s",
                    "medical_candidate_digest",
                )
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.RECOVERY_CORRUPT,
                    agent_id=self._agent.agent_id.value,
                    invocation_id=command.invocation_id,
                    tick=command.tick,
                )
        if command.integrity_hash in self._finalized_hashes:
            _LOG.warning(
                "runtime_restore_pending_idempotent",
                extra={
                    "runtime": {
                        "code": AgentRuntimeErrorCode.FINALIZE_IDEMPOTENT.value,
                        "agent_id": self._agent.agent_id.value,
                        "tick": command.tick,
                        "invocation_id": command.invocation_id,
                    }
                },
            )
            return pending_from_finalization_command(command)
        if self._pending is not None:
            if self._pending.integrity_hash == command.integrity_hash:
                return self._pending
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.PENDING_EXISTS,
                agent_id=self._agent.agent_id.value,
                invocation_id=command.invocation_id,
                tick=command.tick,
            )
        pending = pending_from_finalization_command(command)
        self._pending = pending
        _LOG.debug(
            "runtime_pending_restored",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "tick": command.tick,
                    "invocation_id": command.invocation_id,
                    "status": "restored",
                }
            },
        )
        return pending

    def _preflight_checkpoint_medical_beliefs(self, checkpoint: object) -> None:
        """Validate the medical-belief sidecar before any runtime mutation."""
        from agents.cognition.medical_beliefs import MedicalBeliefLedger
        from simulation.medical_beliefs_config import MEDICAL_BELIEFS_POLICY_ID

        value = getattr(checkpoint, "medical_belief_ledger", None)
        if value is None:
            if (
                self._loop._medical_beliefs_enabled
                and getattr(checkpoint, "processed_invocation_count", 0) > 0
            ):
                _LOG.warning(
                    "medical_beliefs_restore_rejected reason=%s",
                    "missing_required_checkpoint_ledger",
                )
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=self._agent.agent_id.value,
                )
            return
        if (
            type(value) is not MedicalBeliefLedger
            or not self._loop._medical_beliefs_enabled
            or value.owner_id != self._agent.agent_id
            or value.policy_id != MEDICAL_BELIEFS_POLICY_ID
        ):
            _LOG.warning(
                "medical_beliefs_restore_rejected reason=%s",
                "incompatible_checkpoint",
            )
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )

    def _preflight_checkpoint_commons_governance(self, checkpoint: object) -> None:
        """Validate the commons-governance sidecar before any runtime mutation."""
        from agents.cognition.commons_governance import (
            COMMONS_GOVERNANCE_POLICY_ID,
            CommonsLedger,
        )

        value = getattr(checkpoint, "commons_governance_ledger", None)
        enabled = self._loop._commons_governance_enabled()
        if value is None:
            if enabled and getattr(checkpoint, "processed_invocation_count", 0) > 0:
                _LOG.warning(
                    "commons_governance_restore_rejected reason=%s",
                    "missing_required_checkpoint_ledger",
                )
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=self._agent.agent_id.value,
                )
            return
        if (
            type(value) is not CommonsLedger
            or not enabled
            or value.owner_id != self._agent.agent_id
            or value.policy_id != COMMONS_GOVERNANCE_POLICY_ID
        ):
            _LOG.warning(
                "commons_governance_restore_rejected reason=%s",
                "incompatible_checkpoint",
            )
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )

    def _preflight_checkpoint_mediation(self, checkpoint: object) -> None:
        """Validate the mediation field before mutating any runtime state."""
        from agents.cognition.configuration import CognitionMediationMode
        from agents.cognition.mediation import (
            MediationLedger,
            require_owner_mediation,
        )

        value = getattr(checkpoint, "mediation", None)
        mode = getattr(
            self._loop,
            "_mediation_mode",
            CognitionMediationMode.DISABLED,
        )
        if value is None:
            return
        if mode is not CognitionMediationMode.DETERMINISTIC:
            _LOG.warning("mediation_restore_rejected reason=%s", "disabled_target")
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        if type(value) is not MediationLedger:
            _LOG.warning("mediation_restore_rejected reason=%s", "invalid_type")
            raise TypeError("checkpoint mediation must be MediationLedger")
        require_owner_mediation(
            value,
            self._agent.agent_id,
            field_name="checkpoint.mediation",
        )

    def _preflight_checkpoint_institutional_memory(self, checkpoint: object) -> None:
        """Validate institutional memory before any runtime state is assigned."""
        from agents.cognition.configuration import (
            CognitionInstitutionalMemoryMode,
        )
        from agents.cognition.institutional_memory import (
            InstitutionalMemoryLedger,
            require_owner_institutional_memory,
        )

        value = getattr(checkpoint, "institutional_memory", None)
        mode = getattr(
            self._loop,
            "_institutional_memory_mode",
            CognitionInstitutionalMemoryMode.DISABLED,
        )
        if value is None:
            return
        if mode is not CognitionInstitutionalMemoryMode.DETERMINISTIC:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        if type(value) is not InstitutionalMemoryLedger:
            raise TypeError("institutional_memory must be InstitutionalMemoryLedger")
        require_owner_institutional_memory(
            value,
            self._agent.agent_id,
            field_name="AgentRuntimeCheckpoint.institutional_memory",
        )

    def _preflight_checkpoint_institutional_decay(self, checkpoint: object) -> None:
        from agents.cognition.configuration import (
            CognitionInstitutionalDecayMode,
        )
        from agents.cognition.institutional_decay import (
            InstitutionDecayLedger,
            require_owner_institution_decay,
        )

        value = getattr(checkpoint, "institutional_decay", None)
        mode = getattr(
            self._loop,
            "_institutional_decay_mode",
            CognitionInstitutionalDecayMode.DISABLED,
        )
        if value is None:
            return
        if mode is not CognitionInstitutionalDecayMode.DETERMINISTIC:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        if type(value) is not InstitutionDecayLedger:
            raise TypeError("institutional_decay must be InstitutionDecayLedger")
        require_owner_institution_decay(
            value,
            self._agent.agent_id,
            field_name="AgentRuntimeCheckpoint.institutional_decay",
        )
        concepts = getattr(checkpoint, "institution_concepts", None)
        if concepts is not None:
            groups = {
                getattr(concept, "group_key", None)
                for concept in getattr(concepts, "concepts", ())
            }
            if any(binding.group_key not in groups for binding in value.bindings):
                raise ValueError("institutional_decay binding group mismatch")

    def restore_runtime_checkpoint(self, checkpoint: object) -> None:
        """Restore status/internal state/goals from a detached checkpoint."""
        from agents.models import Agent, Goal
        from simulation.run_control import AgentRuntimeCheckpoint

        if type(checkpoint) is not AgentRuntimeCheckpoint:
            raise TypeError("checkpoint must be AgentRuntimeCheckpoint")
        if checkpoint.agent_id != self._agent.agent_id:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        self._preflight_checkpoint_mediation(checkpoint)
        self._preflight_checkpoint_institutional_memory(checkpoint)
        self._preflight_checkpoint_institutional_decay(checkpoint)
        self._preflight_checkpoint_medical_beliefs(checkpoint)
        self._preflight_checkpoint_commons_governance(checkpoint)
        goals = tuple(checkpoint.goals)
        for goal in goals:
            if type(goal) is not Goal:
                raise TypeError("goals entries must be Goal")
        self._agent = Agent(
            agent_id=self._agent.agent_id,
            name=self._agent.name,
            goals=goals,
            drives=self._agent.drives,
        )
        self._status = checkpoint.status
        self._internal_state = checkpoint.internal_state
        self._last_observation_key = checkpoint.last_observation_key
        self._emotional_state = checkpoint.emotional_state
        self._causal_world_model = checkpoint.causal_world_model
        self._theory_of_mind = checkpoint.theory_of_mind
        self._reputation = checkpoint.reputation
        self._territorial_claims = getattr(checkpoint, "territorial_claims", None)
        self._group_formation = getattr(checkpoint, "group_formation", None)
        self._social_norms = getattr(checkpoint, "social_norms", None)
        self._possession_legitimacy = getattr(checkpoint, "possession_legitimacy", None)
        self._structured_commitments = getattr(
            checkpoint, "structured_commitments", None
        )
        self._subjective_valuations = getattr(checkpoint, "subjective_valuations", None)
        self._scarcity_beliefs = getattr(checkpoint, "scarcity_beliefs", None)
        self._acceptance_memories = getattr(checkpoint, "acceptance_memories", None)
        self._social_conventions = getattr(checkpoint, "social_conventions", None)
        self._artifact_interpretations = getattr(
            checkpoint, "artifact_interpretations", None
        )
        self._semantic_naming = getattr(checkpoint, "semantic_naming", None)
        self._symbolic_language = getattr(checkpoint, "symbolic_language", None)
        self._translation = getattr(checkpoint, "translation", None)
        self._institution_concepts = getattr(checkpoint, "institution_concepts", None)
        self._office_concepts = getattr(checkpoint, "office_concepts", None)
        self._organization_concepts = getattr(checkpoint, "organization_concepts", None)
        self._organization_operations = getattr(
            checkpoint, "organization_operations", None
        )
        self._market_institutions = getattr(checkpoint, "market_institutions", None)
        self._emergent_prices = getattr(checkpoint, "emergent_prices", None)
        self._credit_relationships = getattr(checkpoint, "credit_relationships", None)
        self._accounting_ledger = getattr(checkpoint, "accounting_ledger", None)
        if (
            self._accounting_ledger is not None
            and getattr(self._accounting_ledger, "owner_id", None)
            != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        if (
            self._credit_relationships is not None
            and getattr(self._credit_relationships, "owner_id", None)
            != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        if (
            self._emergent_prices is not None
            and getattr(self._emergent_prices, "owner_id", None) != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        if (
            self._market_institutions is not None
            and getattr(self._market_institutions, "owner_id", None)
            != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        if (
            self._organization_operations is not None
            and getattr(self._organization_operations, "owner_id", None)
            != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        self._organization_agency = getattr(checkpoint, "organization_agency", None)
        if (
            self._organization_agency is not None
            and getattr(self._organization_agency, "owner_id", None)
            != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        self._formal_rules = getattr(checkpoint, "formal_rules", None)
        if (
            self._formal_rules is not None
            and getattr(self._formal_rules, "owner_id", None) != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        experiment_ledger = getattr(checkpoint, "experiment_ledger", None)
        if experiment_ledger is not None:
            self._loop.restore_experiment_ledger(
                experiment_ledger, self._agent.agent_id
            )
        replication_ledger = getattr(checkpoint, "replication_ledger", None)
        if replication_ledger is not None:
            self._loop.restore_replication_ledger(
                replication_ledger, self._agent.agent_id
            )
        measurement_ledger = getattr(checkpoint, "measurement_ledger", None)
        if measurement_ledger is not None:
            self._loop.restore_measurement_ledger(
                measurement_ledger, self._agent.agent_id
            )
        scientific_model_ledger = getattr(checkpoint, "scientific_model_ledger", None)
        if scientific_model_ledger is not None:
            self._loop.restore_scientific_model_ledger(
                scientific_model_ledger, self._agent.agent_id
            )
        competing_theory_ledger = getattr(checkpoint, "competing_theory_ledger", None)
        if competing_theory_ledger is not None:
            self._loop.restore_competing_theory_ledger(
                competing_theory_ledger, self._agent.agent_id
            )
        medical_belief_ledger = getattr(checkpoint, "medical_belief_ledger", None)
        if medical_belief_ledger is not None:
            self._loop.restore_medical_belief_ledger(
                medical_belief_ledger, self._agent.agent_id
            )
        commons_governance_ledger = getattr(
            checkpoint, "commons_governance_ledger", None
        )
        if commons_governance_ledger is not None:
            self._loop.restore_commons_governance_ledger(
                commons_governance_ledger, self._agent.agent_id
            )
        self._disputes = getattr(checkpoint, "disputes", None)
        if (
            self._disputes is not None
            and getattr(self._disputes, "owner_id", None) != self._agent.agent_id.value
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        self._evidence = getattr(checkpoint, "evidence", None)
        if (
            self._evidence is not None
            and getattr(self._evidence, "owner_id", None) != self._agent.agent_id.value
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        self._representation = getattr(checkpoint, "representation", None)
        self._diplomacy = getattr(checkpoint, "diplomacy", None)
        self._organized_conflict = getattr(checkpoint, "organized_conflict", None)
        self._borders = getattr(checkpoint, "borders", None)
        restored_migration = getattr(checkpoint, "migration_displacement", None)
        if (
            restored_migration is not None
            and getattr(restored_migration, "owner_id", None) != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        self._migration_displacement = restored_migration
        if (
            self._representation is not None
            and getattr(self._representation, "owner_id", None)
            != self._agent.agent_id.value
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        if (
            self._organization_concepts is not None
            and getattr(self._organization_concepts, "owner_id", None)
            != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        if (
            self._office_concepts is not None
            and getattr(self._office_concepts, "owner_id", None) != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        self._collective_decisions = getattr(checkpoint, "collective_decisions", None)
        if (
            self._collective_decisions is not None
            and getattr(self._collective_decisions, "owner_id", None)
            != self._agent.agent_id
        ):
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=self._agent.agent_id.value,
            )
        self._mediation = getattr(checkpoint, "mediation", None)
        self._institutional_memory = getattr(checkpoint, "institutional_memory", None)
        self._institutional_decay = getattr(checkpoint, "institutional_decay", None)
        self._cultural_narratives = getattr(checkpoint, "cultural_narratives", None)
        self._developmental_knowledge = getattr(
            checkpoint, "developmental_knowledge", None
        )
        self._mentorship = getattr(checkpoint, "mentorship", None)
        self._cultural_features = getattr(checkpoint, "cultural_features", None)
        self._practical_knowledge = getattr(checkpoint, "practical_knowledge", None)
        self._cultural_restored = True
        self._cultural_fresh_channels = set()
        self._competence = checkpoint.competence_model
        self._recipe_beliefs = getattr(checkpoint, "recipe_beliefs", None)
        self._advice = checkpoint.declarative_advice
        self._reflection_cursor = checkpoint.reflection_cursor
        self._decision_journal = cast(
            "tuple[SubjectiveDecisionRecord, ...] | None", checkpoint.decision_journal
        )
        self._remembered_decisions = cast(
            "tuple[RememberedDecision, ...] | None", checkpoint.remembered_decisions
        )
        self._identity_cursor = checkpoint.identity_cursor
        if checkpoint.identity_cursor is None:
            self._applied_identity_operation_ids = set()
            _LOG.debug(
                "identity_cursor_absent",
                extra={"owner_id": self._agent.agent_id.value},
            )
        else:
            cursor = cast("IdentityCursor", checkpoint.identity_cursor)
            self._applied_identity_operation_ids = set(cursor.operation_ids)
            _LOG.debug(
                "identity_cursor_restored",
                extra={
                    "tick": cursor.last_applied_tick,
                    "operation_count": len(cursor.operation_ids),
                },
            )
        self._pending = None
        emotion = self._emotional_state
        _LOG.debug(
            "runtime_checkpoint_restored",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "status": self._status.value,
                    "processed_invocation_count": checkpoint.processed_invocation_count,
                    "finalized_hash_count": checkpoint.finalized_hash_count,
                    "emotional_state_present": emotion is not None,
                    "emotional_kind_count": (
                        0 if emotion is None else len(emotion.intensities)
                    ),
                }
            },
        )

    def export_lineage_owner_state(self) -> object:
        """Export only the detached owner state used by lineage projection."""
        return self.export_runtime_checkpoint()

    def _snapshot_legacy_beliefs_for_research(self) -> tuple[Belief, ...]:
        """Return the live owner's legacy belief snapshot for research inspection.

        Trusted in-process accessor used only by the guarded runner boundary
        exporter. It never mutates state or installs a sink.
        """
        if self._status is not AgentRuntimeStatus.ACTIVE:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.INVALID_INPUT,
                agent_id=self._agent.agent_id.value,
            )
        return self._belief_reader.snapshot()

    def export_runtime_checkpoint(self) -> object:
        """Export detached runtime state for rehydration."""
        from simulation.retired_owners import RetiredOwnerRecord
        from simulation.run_control import AgentRuntimeCheckpoint

        if self._retired is not None:
            assert type(self._retired) is RetiredOwnerRecord
            return self._retired.runtime_checkpoint
        return AgentRuntimeCheckpoint(
            agent_id=self._agent.agent_id,
            status=self._status,
            internal_state=self._internal_state,
            last_observation_key=self._last_observation_key,
            processed_invocation_count=len(self._processed_invocations),
            finalized_hash_count=len(self._finalized_hashes),
            goals=self._agent.goals,
            emotional_state=self._emotional_state,
            causal_world_model=self._causal_world_model,
            theory_of_mind=self._theory_of_mind,
            office_concepts=self._office_concepts,
            organization_concepts=self._organization_concepts,
            organization_operations=self._organization_operations,
            market_institutions=self._market_institutions,
            emergent_prices=self._emergent_prices,
            credit_relationships=self._credit_relationships,
            accounting_ledger=self._accounting_ledger,
            organization_agency=self._organization_agency,
            formal_rules=self._formal_rules,
            experiment_ledger=self._loop.experiment_ledger_if_present(),
            replication_ledger=self._loop.replication_ledger_if_present(),
            measurement_ledger=self._loop.measurement_ledger_if_present(),
            scientific_model_ledger=(self._loop.scientific_model_ledger_if_present()),
            competing_theory_ledger=(self._loop.competing_theory_ledger_if_present()),
            medical_belief_ledger=(self._loop.medical_belief_ledger_if_present()),
            commons_governance_ledger=(
                self._loop.commons_governance_ledger_if_present()
            ),
            disputes=self._disputes,
            evidence=self._evidence,
            representation=self._representation,
            diplomacy=self._diplomacy,
            organized_conflict=self._organized_conflict,
            borders=self._borders,
            migration_displacement=self._migration_displacement,
            collective_decisions=self._collective_decisions,
            mediation=self._mediation,
            institutional_memory=self._institutional_memory,
            institutional_decay=self._institutional_decay,
            reputation=self._reputation,
            territorial_claims=self._territorial_claims,
            group_formation=self._group_formation,
            social_norms=self._social_norms,
            social_conventions=self._social_conventions,
            artifact_interpretations=self._artifact_interpretations,
            semantic_naming=self._semantic_naming,
            symbolic_language=self._symbolic_language,
            translation=self._translation,
            institution_concepts=self._institution_concepts,
            cultural_narratives=self._cultural_narratives,
            developmental_knowledge=self._developmental_knowledge,
            mentorship=self._mentorship,
            cultural_features=self._cultural_features,
            practical_knowledge=self._practical_knowledge,
            competence_model=self._competence,
            declarative_advice=self._advice,
            recipe_beliefs=self._recipe_beliefs,
            reflection_cursor=self._reflection_cursor,
            decision_journal=self._decision_journal,
            remembered_decisions=self._remembered_decisions,
            identity_cursor=self._identity_cursor,
            possession_legitimacy=self._possession_legitimacy,
            structured_commitments=self._structured_commitments,
            subjective_valuations=self._subjective_valuations,
            scarcity_beliefs=self._scarcity_beliefs,
            acceptance_memories=self._acceptance_memories,
        )

    @property
    def retired_record(self) -> object | None:
        """Frozen retirement record, or ``None`` while the owner is live."""
        return self._retired

    @property
    def terminal_tick(self) -> int | None:
        return self._terminal_tick

    def retirement_cultural_channels(self) -> frozenset[str]:
        return frozenset(self._enabled_cultural_channels())

    def retirement_civilization_flags(self) -> tuple[tuple[str, bool], ...]:
        keys = (
            "_group_formation_mode",
            "_institution_concept_mode",
            "_office_succession_mode",
            "_institutional_decay_mode",
        )
        return tuple(
            (
                key,
                getattr(getattr(self._loop, key, None), "value", None)
                == "deterministic",
            )
            for key in keys
        )

    def _reject_if_retired(self, operation: str) -> None:
        if self._retired is not None:
            from simulation.retired_owners import RetiredOwnerError

            raise RetiredOwnerError(operation)

    def freeze_terminal(self, record: object) -> None:
        """Install frozen owner state and release live cognition graphs."""
        from simulation.retired_owners import RetiredOwnerError, RetiredOwnerRecord

        if self._retired is not None:
            if self._retired is record:
                return
            raise RetiredOwnerError("already_retired")
        if type(record) is not RetiredOwnerRecord:
            raise TypeError("record must be RetiredOwnerRecord")
        if self._status is not AgentRuntimeStatus.TERMINAL:
            raise ValueError("retirement requires terminal runtime status")
        if record.agent_id != self._agent.agent_id:
            raise ValueError("retirement record owner mismatch")
        if self._pending is not None or self._reflection_capture is not None:
            raise ValueError("retirement requires no pending finalization")
        self._retired = record
        self._loop = cast("CognitiveLoop", None)
        self._memory_reader = cast("MemoryReader", None)
        self._memory_writer = cast("MemoryWriter", None)
        self._belief_reader = cast("BeliefReader", None)
        self._belief_writer = cast("BeliefWriter", None)
        self._semantic_belief_reader = cast("SemanticBeliefReader", None)
        self._relationship_reader = cast("RelationshipReader", None)
        self._subjective_state = cast("SubjectiveStateService", None)
        self._memory_service = cast("MemoryService", None)
        self._inbox = cast("InboxSource", None)
        self._invocation_ids = cast("InvocationIdSource", None)
        self._cognition_trace_repository = cast("CognitionTraceRepository", None)
        self._scientific_evidence = cast("ScientificEvidenceRepository", None)
        _LOG.info(
            "runtime_retired",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "terminal_tick": self._terminal_tick,
                }
            },
        )

    def export_fork_state(self) -> AgentRuntimeForkState:
        """Export every process-local runtime field needed for continuation."""
        from simulation.fork_checkpoint import (
            AUDIT_FIELD_NAMES,
            AgentRuntimeForkState,
            ForkCheckpointError,
        )

        if self._retired is not None:
            from simulation.retired_owners import RetiredOwnerRecord

            assert type(self._retired) is RetiredOwnerRecord
            return self._retired.runtime_fork_state
        if self._pending is not None or self._reflection_capture is not None:
            raise ForkCheckpointError(
                "fork_boundary_not_finalized", "runtime has a pending finalization"
            )
        if self._counterfactual_capture is not None:
            raise ForkCheckpointError(
                "fork_boundary_not_finalized", "runtime has an open capture"
            )
        if type(self._invocation_ids) is not SequentialInvocationIds:
            raise ForkCheckpointError(
                "fork_state_unsupported", "custom invocation id source"
            )
        if type(self._inbox) is not EmptyInbox:
            raise ForkCheckpointError("fork_state_unsupported", "custom inbox source")
        loop_export = getattr(self._loop, "export_fork_state", None)
        if not callable(loop_export):
            raise ForkCheckpointError("fork_state_unsupported", "custom cognitive loop")
        memory_export = getattr(self._memory_writer, "export_fork_state", None)
        belief_export = getattr(self._belief_writer, "export_fork_state", None)
        if not callable(memory_export) or not callable(belief_export):
            raise ForkCheckpointError(
                "fork_state_unsupported", "legacy stores are not fork capable"
            )
        audits = tuple(
            (name, tuple(getattr(self, f"_{name}"))) for name in AUDIT_FIELD_NAMES
        )
        state = AgentRuntimeForkState(
            checkpoint=self.export_runtime_checkpoint(),  # type: ignore[arg-type]
            processed_invocations=frozenset(self._processed_invocations),
            finalized_hashes=frozenset(self._finalized_hashes),
            invocation_counts=tuple(
                (agent_id, tick, count)
                for (agent_id, tick), count in sorted(
                    self._invocation_ids._counts.items()
                )
            ),
            goal_revision_counters=tuple(sorted(self._goal_revision_counters.items())),
            applied_identity_operation_ids=frozenset(
                self._applied_identity_operation_ids
            ),
            applied_reflection_operation_ids=frozenset(
                self._applied_reflection_operation_ids
            ),
            legacy_memories=tuple(memory_export()),
            legacy_beliefs=tuple(belief_export()),
            cultural_restored=self._cultural_restored,
            cultural_fresh_channels=frozenset(self._cultural_fresh_channels),
            counterfactual_state=self._counterfactual_state,
            loop_state=loop_export(),
            audits=audits,
        )
        _LOG.debug(
            "runtime_fork_state_exported",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "processed_invocation_count": len(self._processed_invocations),
                    "finalized_hash_count": len(self._finalized_hashes),
                    "audit_family_count": len(audits),
                }
            },
        )
        return state

    def restore_fork_state(self, state: AgentRuntimeForkState) -> None:
        """Install a complete runtime continuation state into a fresh runtime."""
        from simulation.fork_checkpoint import (
            AUDIT_FIELD_NAMES,
            AgentRuntimeForkState,
            ForkCheckpointError,
        )

        if type(state) is not AgentRuntimeForkState:
            raise ForkCheckpointError("fork_state_unsupported", "invalid state")
        if self._retired is not None:
            from simulation.retired_owners import RetiredOwnerError

            raise RetiredOwnerError("restore_fork_state")
        if state.checkpoint.agent_id != self._agent.agent_id:
            raise ForkCheckpointError("fork_roster_mismatch", "runtime owner mismatch")
        if self._pending is not None:
            raise ForkCheckpointError(
                "fork_destination_not_empty", "runtime already has pending state"
            )
        if type(self._invocation_ids) is not SequentialInvocationIds:
            raise ForkCheckpointError(
                "fork_state_unsupported", "custom invocation id source"
            )
        if type(self._inbox) is not EmptyInbox:
            raise ForkCheckpointError("fork_state_unsupported", "custom inbox source")
        self.restore_runtime_checkpoint(state.checkpoint)
        self._processed_invocations = set(state.processed_invocations)
        self._finalized_hashes = set(state.finalized_hashes)
        self._goal_revision_counters = dict(state.goal_revision_counters)
        self._applied_identity_operation_ids = set(state.applied_identity_operation_ids)
        self._applied_reflection_operation_ids = set(
            state.applied_reflection_operation_ids
        )
        self._cultural_restored = state.cultural_restored
        self._cultural_fresh_channels = set(state.cultural_fresh_channels)
        self._counterfactual_state = state.counterfactual_state
        loop_restore = getattr(self._loop, "restore_fork_state", None)
        if not callable(loop_restore):
            raise ForkCheckpointError("fork_state_unsupported", "custom cognitive loop")
        loop_restore(state.loop_state)
        self._invocation_ids._counts = {
            (agent_id, tick): count for agent_id, tick, count in state.invocation_counts
        }
        for name, values in state.audits:
            if name not in AUDIT_FIELD_NAMES:
                raise ForkCheckpointError(
                    "fork_state_unsupported", "unknown audit family"
                )
            setattr(self, f"_{name}", list(values))
        memory_restore = getattr(self._memory_writer, "restore_fork_state", None)
        belief_restore = getattr(self._belief_writer, "restore_fork_state", None)
        if not callable(memory_restore) or not callable(belief_restore):
            raise ForkCheckpointError(
                "fork_state_unsupported", "legacy stores are not fork capable"
            )
        memory_restore(state.legacy_memories)
        belief_restore(state.legacy_beliefs)
        _LOG.debug(
            "runtime_fork_state_restored",
            extra={
                "runtime": {
                    "agent_id": self._agent.agent_id.value,
                    "processed_invocation_count": len(self._processed_invocations),
                    "finalized_hash_count": len(self._finalized_hashes),
                    "audit_family_count": len(state.audits),
                }
            },
        )

    async def process_observation(
        self,
        observation: Observation,
        *,
        token: TickToken,
    ) -> AgentStepResult:
        """One-call path: prepare, bind proposed command, finalize immediately.

        Prefer prepare/bind/finalize around objective commit for runner ticks.
        """
        prepared = await self.prepare_observation(observation, token=token)
        if type(prepared) is AgentStepResult:
            return prepared
        assert isinstance(prepared, PreparedObservation)
        pending = await self.bind_effective_command(prepared)
        return await self.finalize_pending(pending)

    async def _apply_pending_side_effects(
        self, pending: PendingRuntimeFinalization
    ) -> None:
        # Legacy WRITE_BELIEF intents still use the sync belief writer.
        for intent in pending.loop_result.memory_update_intents:
            if intent.kind is MemoryUpdateKind.WRITE_BELIEF:
                assert intent.belief is not None
                self._belief_writer.write(intent.belief)
        if pending.subjective_batch is not None:
            if self._subjective_state is None:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.SUBJECTIVE_APPLY_FAILED,
                    agent_id=self._agent.agent_id.value,
                    invocation_id=pending.invocation_id,
                    tick=pending.tick,
                )
            try:
                receipt = await self._subjective_state.commit(pending.subjective_batch)
            except SubjectiveStateError as exc:
                if pending.loop_result.identity_revisions:
                    _LOG.error(
                        "identity_apply_rejected",
                        extra={"reason_code": exc.code.value},
                    )
                _LOG.error(
                    "runtime_subjective_apply_failed",
                    extra={
                        "runtime": {
                            "code": AgentRuntimeErrorCode.SUBJECTIVE_APPLY_FAILED.value,
                            "agent_id": self._agent.agent_id.value,
                            "tick": pending.tick,
                            "invocation_id": pending.invocation_id,
                            "reason_code": exc.code.value,
                            "adapter": exc.adapter,
                        }
                    },
                )
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.SUBJECTIVE_APPLY_FAILED,
                    agent_id=self._agent.agent_id.value,
                    invocation_id=pending.invocation_id,
                    tick=pending.tick,
                ) from None
            _LOG.debug(
                "runtime_subjective_apply_complete",
                extra={
                    "runtime": {
                        "agent_id": self._agent.agent_id.value,
                        "tick": pending.tick,
                        "invocation_id": pending.invocation_id,
                        "revision": receipt.revision,
                        "idempotent": receipt.idempotent,
                        "status": "ok",
                    }
                },
            )
            self._log_identity_applied(
                pending.loop_result.identity_revisions,
                batch_idempotent=receipt.idempotent,
                tick=pending.tick,
            )
            await self._finish_offline_consolidation(pending)
            return
        await self._apply_memory_side_effects(
            agent_id=self._agent.agent_id,
            tick=pending.tick,
            invocation_id=pending.invocation_id,
            intents=pending.loop_result.memory_update_intents,
            pending_accesses=pending.loop_result.pending_accesses,
            pending_reconsolidation=pending.loop_result.pending_reconsolidation,
            pending_semanticization=pending.loop_result.pending_semanticization,
            offline_consolidation=pending.loop_result.offline_consolidation,
            reflection=pending.loop_result.reflection,
            identity_revisions=pending.loop_result.identity_revisions,
        )
        await self._finish_offline_consolidation(pending)

    def _build_subjective_batch(
        self,
        *,
        agent_id: AgentId,
        tick: int,
        invocation_id: str,
        intents: Sequence[MemoryUpdateIntent],
        pending_accesses: Sequence[MemoryAccessReceipt],
        pending_reconsolidation: object | None,
        pending_semanticization: object | None = None,
        offline_consolidation: object | None = None,
        reflection: object | None = None,
        identity_revisions: Sequence[object] = (),
    ) -> SubjectiveMutationBatch | None:
        if self._subjective_state is None:
            return None
        from memory.beliefs import BeliefRevisionRequest
        from memory.models import ReconsolidationIntent, ReconstructionRecord
        from social.relationships import RelationshipRevisionRequest

        writes: list[MemoryTrace] = []
        belief_revisions: list[BeliefRevisionRequest] = []
        relationship_revisions: list[RelationshipRevisionRequest] = []
        for intent in intents:
            if intent.kind is MemoryUpdateKind.WRITE_MEMORY:
                assert intent.memory is not None
                writes.append(intent.memory)
            elif intent.kind is MemoryUpdateKind.WRITE_BELIEF:
                continue
            elif intent.kind is MemoryUpdateKind.REVISE_SEMANTIC_BELIEF:
                assert type(intent.belief_revision) is BeliefRevisionRequest
                belief_revisions.append(intent.belief_revision)
            elif intent.kind is MemoryUpdateKind.REVISE_RELATIONSHIP:
                assert type(intent.relationship_revision) is RelationshipRevisionRequest
                relationship_revisions.append(intent.relationship_revision)
        reconstructions: tuple[ReconstructionRecord, ...] = ()
        if pending_reconsolidation is not None:
            if type(pending_reconsolidation) is not ReconsolidationIntent:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            writes.append(pending_reconsolidation.derived_trace)
            reconstructions = (pending_reconsolidation.record,)
        if pending_semanticization is not None:
            if type(pending_semanticization) is not BeliefRevisionRequest:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            if pending_semanticization.owner_id != agent_id:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            belief_revisions.append(pending_semanticization)
            _LOG.debug(
                "runtime_semanticization_queued",
                extra={
                    "runtime": {
                        "agent_id": agent_id.value,
                        "tick": tick,
                        "invocation_id": invocation_id,
                        "semanticization_pending": True,
                        "belief_id_present": pending_semanticization.belief_id
                        is not None,
                    }
                },
            )
        _extend_consolidation_writes(
            offline_consolidation,
            writes=writes,
            belief_revisions=belief_revisions,
            relationship_revisions=relationship_revisions,
        )
        _extend_reflection_writes(
            reflection,
            belief_revisions=belief_revisions,
            relationship_revisions=relationship_revisions,
            applied=self._applied_reflection_operation_ids,
        )
        _extend_identity_revisions(
            identity_revisions,
            agent_id=agent_id,
            tick=tick,
            invocation_id=invocation_id,
            belief_revisions=belief_revisions,
            applied=self._applied_identity_operation_ids,
        )
        return SubjectiveMutationBatch(
            operation_id=subjective_operation_id(
                owner_id=agent_id, invocation_id=invocation_id
            ),
            logical_tick=tick,
            memory_writes=tuple(writes),
            memory_accesses=tuple(pending_accesses),
            reconstructions=reconstructions,
            belief_revisions=tuple(belief_revisions),
            relationship_revisions=tuple(relationship_revisions),
            expected_revision=self._subjective_state.revision,
        )

    async def _apply_memory_side_effects(
        self,
        *,
        agent_id: AgentId,
        tick: int,
        invocation_id: str,
        intents: Sequence[MemoryUpdateIntent],
        pending_accesses: Sequence[MemoryAccessReceipt],
        pending_reconsolidation: object | None = None,
        pending_semanticization: object | None = None,
        offline_consolidation: object | None = None,
        reflection: object | None = None,
        identity_revisions: Sequence[object] = (),
    ) -> None:
        from memory.beliefs import BeliefRevisionRequest
        from memory.models import ReconsolidationIntent, ReconstructionRecord
        from social.relationships import RelationshipRevisionRequest

        writes: list[MemoryTrace] = []
        belief_revisions: list[BeliefRevisionRequest] = []
        relationship_revisions: list[RelationshipRevisionRequest] = []
        for intent in intents:
            if intent.kind is MemoryUpdateKind.WRITE_MEMORY:
                assert intent.memory is not None
                writes.append(intent.memory)
            elif intent.kind is MemoryUpdateKind.WRITE_BELIEF:
                assert intent.belief is not None
                self._belief_writer.write(intent.belief)
            elif intent.kind is MemoryUpdateKind.REVISE_SEMANTIC_BELIEF:
                assert type(intent.belief_revision) is BeliefRevisionRequest
                belief_revisions.append(intent.belief_revision)
            elif intent.kind is MemoryUpdateKind.REVISE_RELATIONSHIP:
                assert type(intent.relationship_revision) is RelationshipRevisionRequest
                relationship_revisions.append(intent.relationship_revision)
            else:  # pragma: no cover - closed enum
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )

        reconsolidation_count = 0
        reconstructions: tuple[ReconstructionRecord, ...] = ()
        if pending_reconsolidation is not None:
            if type(pending_reconsolidation) is not ReconsolidationIntent:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            if pending_reconsolidation.record.owner_id != agent_id:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            derived = pending_reconsolidation.derived_trace
            if derived.owner_id != agent_id:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            writes.append(derived)
            reconsolidation_count = 1
            reconstructions = (pending_reconsolidation.record,)

        if pending_semanticization is not None:
            if type(pending_semanticization) is not BeliefRevisionRequest:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            if pending_semanticization.owner_id != agent_id:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            belief_revisions.append(pending_semanticization)
            _LOG.debug(
                "runtime_semanticization_apply",
                extra={
                    "runtime": {
                        "agent_id": agent_id.value,
                        "tick": tick,
                        "invocation_id": invocation_id,
                        "semanticization_pending": True,
                        "belief_id_present": pending_semanticization.belief_id
                        is not None,
                    }
                },
            )

        if self._subjective_state is not None:
            if self._subjective_state.scope.owner_id != agent_id:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            subjective_batch = SubjectiveMutationBatch(
                operation_id=subjective_operation_id(
                    owner_id=agent_id, invocation_id=invocation_id
                ),
                logical_tick=tick,
                memory_writes=tuple(writes),
                memory_accesses=tuple(pending_accesses),
                reconstructions=reconstructions,
                belief_revisions=tuple(belief_revisions),
                relationship_revisions=tuple(relationship_revisions),
                expected_revision=self._subjective_state.revision,
            )
            try:
                receipt = await self._subjective_state.commit(subjective_batch)
            except SubjectiveStateError as exc:
                if identity_revisions:
                    _LOG.error(
                        "identity_apply_rejected",
                        extra={"reason_code": exc.code.value},
                    )
                _LOG.error(
                    "runtime_subjective_apply_failed",
                    extra={
                        "runtime": {
                            "code": AgentRuntimeErrorCode.SUBJECTIVE_APPLY_FAILED.value,
                            "agent_id": agent_id.value,
                            "tick": tick,
                            "invocation_id": invocation_id,
                            "reason_code": exc.code.value,
                            "adapter": exc.adapter,
                        }
                    },
                )
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.SUBJECTIVE_APPLY_FAILED,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                ) from None
            _LOG.debug(
                "runtime_subjective_apply_complete",
                extra={
                    "runtime": {
                        "agent_id": agent_id.value,
                        "tick": tick,
                        "invocation_id": invocation_id,
                        "revision": receipt.revision,
                        "memory_write_count": receipt.memory_written_count,
                        "belief_revision_count": receipt.belief_revision_count,
                        "relationship_revision_count": (
                            receipt.relationship_revision_count
                        ),
                        "idempotent": receipt.idempotent,
                        "status": "ok",
                    }
                },
            )
            self._log_identity_applied(
                identity_revisions,
                batch_idempotent=receipt.idempotent,
                tick=tick,
            )
            self._link_commitment_traces(writes)
            return

        if belief_revisions or relationship_revisions:
            _LOG.debug(
                "runtime_deferred_subjective_intents",
                extra={
                    "runtime": {
                        "agent_id": agent_id.value,
                        "tick": tick,
                        "invocation_id": invocation_id,
                        "deferred_count": (
                            len(belief_revisions) + len(relationship_revisions)
                        ),
                    }
                },
            )

        _extend_consolidation_writes(
            offline_consolidation,
            writes=writes,
            belief_revisions=belief_revisions,
            relationship_revisions=relationship_revisions,
        )
        _extend_reflection_writes(
            reflection,
            belief_revisions=belief_revisions,
            relationship_revisions=relationship_revisions,
            applied=self._applied_reflection_operation_ids,
        )
        _extend_identity_revisions(
            identity_revisions,
            agent_id=agent_id,
            tick=tick,
            invocation_id=invocation_id,
            belief_revisions=belief_revisions,
            applied=self._applied_identity_operation_ids,
        )
        if self._memory_service is not None:
            if self._memory_service.scope.owner_id != agent_id:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                )
            memory_batch = MemoryMutationBatch(
                writes=tuple(writes),
                accesses=tuple(pending_accesses),
                reconstructions=reconstructions,
                operation_id=invocation_id,
            )
            try:
                applied = await self._memory_service.apply(memory_batch)
            except MemoryServiceError as exc:
                _LOG.error(
                    "runtime_memory_apply_failed",
                    extra={
                        "runtime": {
                            "code": AgentRuntimeErrorCode.MEMORY_APPLY_FAILED.value,
                            "agent_id": agent_id.value,
                            "tick": tick,
                            "invocation_id": invocation_id,
                            "reason_code": exc.code.value,
                        }
                    },
                )
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.MEMORY_APPLY_FAILED,
                    agent_id=agent_id.value,
                    invocation_id=invocation_id,
                    tick=tick,
                ) from None
            _LOG.debug(
                "runtime_memory_apply_complete",
                extra={
                    "runtime": {
                        "agent_id": agent_id.value,
                        "tick": tick,
                        "invocation_id": invocation_id,
                        "write_count": applied.written_count,
                        "access_count": applied.access_applied_count,
                        "access_idempotent_count": applied.access_idempotent_count,
                        "reconstruction_written_count": (
                            applied.reconstruction_written_count
                        ),
                        "reconsolidation_count": reconsolidation_count,
                        "status": "ok",
                    }
                },
            )
            self._link_commitment_traces(writes)
            if reconsolidation_count:
                _LOG.info(
                    "runtime_reconsolidation_committed",
                    extra={
                        "runtime": {
                            "agent_id": agent_id.value,
                            "tick": tick,
                            "invocation_id": invocation_id,
                            "reconsolidation_count": reconsolidation_count,
                        }
                    },
                )
            return

        if pending_accesses:
            _LOG.warning(
                "runtime_pending_accesses_dropped",
                extra={
                    "runtime": {
                        "agent_id": agent_id.value,
                        "tick": tick,
                        "invocation_id": invocation_id,
                        "access_count": len(pending_accesses),
                        "reason_code": "memory_service_absent",
                    }
                },
            )
        for write in writes:
            self._memory_writer.write(write)

    def _log_identity_applied(
        self,
        requests: Sequence[object],
        *,
        batch_idempotent: bool,
        tick: int,
    ) -> None:
        from agents.cognition.identity import IdentityCursor
        from memory.beliefs import BeliefRevisionRequest

        identity_requests = tuple(
            item for item in requests if type(item) is BeliefRevisionRequest
        )
        if not identity_requests:
            return
        fresh: list[str] = []
        for request in identity_requests:
            operation_id = request.operation_id
            if operation_id in self._applied_identity_operation_ids:
                continue
            if operation_id in fresh:
                continue
            fresh.append(operation_id)
        if fresh:
            self._applied_identity_operation_ids.update(fresh)
            self._identity_cursor = IdentityCursor(
                owner_id=self._agent.agent_id,
                last_applied_tick=tick,
                operation_ids=tuple(fresh),
            )
        if batch_idempotent:
            created = 0
            revised = 0
            idempotent = len(identity_requests)
        else:
            created, revised, idempotent = _classify_identity_results(
                identity_requests, self._semantic_belief_reader
            )
        _LOG.debug(
            "identity_applied",
            extra={
                "created_count": created,
                "revised_count": revised,
                "idempotent_count": idempotent,
            },
        )

    async def _finish_offline_consolidation(
        self, pending: PendingRuntimeFinalization
    ) -> None:
        plan = pending.loop_result.offline_consolidation
        if plan is None:
            return
        forget_ids = plan.selection.soft_forget_ids
        try:
            if self._memory_service is not None and forget_ids:
                await self._memory_service.forget_selected_ids(
                    forget_ids, tick=pending.tick
                )
        except Exception as exc:
            _LOG.error(
                "offline_consolidation_aborted agent_id=%s tick=%s "
                "reason_code=apply_failed error_type=%s",
                self._agent.agent_id.value,
                pending.tick,
                type(exc).__name__,
            )
            raise
        self._offline_consolidation_audits.append(plan.audit)
        _LOG.debug(
            "offline_consolidation_applied agent_id=%s tick=%s mode=%s "
            "merge_count=%s strengthen_count=%s soft_forget_count=%s",
            self._agent.agent_id.value,
            pending.tick,
            plan.audit.mode,
            plan.audit.merge_count,
            plan.audit.strengthen_count,
            plan.audit.soft_forget_count,
        )

    def export_offline_consolidation_audits(self) -> tuple[object, ...]:
        return tuple(self._offline_consolidation_audits)

    def _enabled_cultural_channels(self) -> set[str]:
        from simulation.cultural_evidence import CULTURAL_EVIDENCE_CHANNELS

        return {
            channel
            for channel in CULTURAL_EVIDENCE_CHANNELS
            if self._cultural_channel_enabled(channel)
        }

    def _cultural_channel_enabled(self, channel: str) -> bool:
        from agents.cognition.configuration import (
            CognitionCulturalNarrativeMode,
            CognitionSemanticNamingMode,
        )
        from simulation.cultural_evidence import (
            CULTURAL_EVIDENCE_CHANNEL_CULTURAL_FEATURES,
            CULTURAL_EVIDENCE_CHANNEL_NARRATIVES,
            CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE,
            CULTURAL_EVIDENCE_CHANNEL_TERMINOLOGY,
        )

        if self._retired is not None:
            from simulation.retired_owners import RetiredOwnerRecord

            assert type(self._retired) is RetiredOwnerRecord
            return channel in self._retired.cultural_channels
        if channel == CULTURAL_EVIDENCE_CHANNEL_CULTURAL_FEATURES:
            return getattr(self._loop, "_cultural_features_spec", None) is not None
        if channel == CULTURAL_EVIDENCE_CHANNEL_TERMINOLOGY:
            mode = getattr(
                self._loop,
                "_semantic_naming_mode",
                CognitionSemanticNamingMode.DISABLED,
            )
            return mode is CognitionSemanticNamingMode.DETERMINISTIC
        if channel == CULTURAL_EVIDENCE_CHANNEL_NARRATIVES:
            mode = getattr(
                self._loop,
                "_cultural_narrative_mode",
                CognitionCulturalNarrativeMode.DISABLED,
            )
            return mode is CognitionCulturalNarrativeMode.DETERMINISTIC
        if channel == CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE:
            return getattr(self._loop, "_knowledge_genealogy_spec", None) is not None
        raise ValueError("channel: unknown_channel")

    def _cultural_ledger_for(self, channel: str) -> object | None:
        from simulation.cultural_evidence import (
            CULTURAL_EVIDENCE_CHANNEL_CULTURAL_FEATURES,
            CULTURAL_EVIDENCE_CHANNEL_NARRATIVES,
            CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE,
            CULTURAL_EVIDENCE_CHANNEL_TERMINOLOGY,
        )

        if channel == CULTURAL_EVIDENCE_CHANNEL_CULTURAL_FEATURES:
            return self._cultural_features
        if channel == CULTURAL_EVIDENCE_CHANNEL_TERMINOLOGY:
            return self._semantic_naming
        if channel == CULTURAL_EVIDENCE_CHANNEL_NARRATIVES:
            return self._cultural_narratives
        if channel == CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE:
            return self._practical_knowledge
        raise ValueError("channel: unknown_channel")

    def _cultural_channel_export(self, channel: str) -> CulturalChannelExport:
        from simulation.cultural_evidence import (
            CULTURAL_EVIDENCE_BASIS_CARRIED_LEDGER,
            CULTURAL_EVIDENCE_BASIS_CHANNEL_OFF,
            CULTURAL_EVIDENCE_BASIS_FRESH_EMPTY,
            CULTURAL_EVIDENCE_BASIS_RESTORED_LEDGER,
            CULTURAL_EVIDENCE_BASIS_UNAVAILABLE,
            CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
            CULTURAL_EVIDENCE_COVERAGE_DISABLED,
            CULTURAL_EVIDENCE_COVERAGE_MISSING,
            CulturalChannelExport,
        )

        if not self._cultural_channel_enabled(channel):
            return CulturalChannelExport(
                channel=channel,
                enabled=False,
                coverage=CULTURAL_EVIDENCE_COVERAGE_DISABLED,
                basis=CULTURAL_EVIDENCE_BASIS_CHANNEL_OFF,
            )
        ledger = self._cultural_ledger_for(channel)
        if ledger is not None:
            return CulturalChannelExport(
                channel=channel,
                enabled=True,
                coverage=CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
                basis=(
                    CULTURAL_EVIDENCE_BASIS_RESTORED_LEDGER
                    if self._cultural_restored
                    else CULTURAL_EVIDENCE_BASIS_CARRIED_LEDGER
                ),
                ledger=ledger,
            )
        if channel in self._cultural_fresh_channels:
            return CulturalChannelExport(
                channel=channel,
                enabled=True,
                coverage=CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
                basis=CULTURAL_EVIDENCE_BASIS_FRESH_EMPTY,
            )
        return CulturalChannelExport(
            channel=channel,
            enabled=True,
            coverage=CULTURAL_EVIDENCE_COVERAGE_MISSING,
            basis=CULTURAL_EVIDENCE_BASIS_UNAVAILABLE,
        )

    def export_cultural_owner_state(
        self, *, generation_index: int, living: bool
    ) -> CulturalOwnerExport:
        """Return all four owner channel exports at a finalized boundary."""
        from simulation.cultural_evidence import (
            CULTURAL_EVIDENCE_CHANNELS,
            CulturalOwnerExport,
        )

        return CulturalOwnerExport(
            owner_id=self._agent.agent_id,
            generation_index=generation_index,
            living=living,
            channels=tuple(
                self._cultural_channel_export(channel)
                for channel in CULTURAL_EVIDENCE_CHANNELS
            ),
        )

    def export_civilization_owner_state(
        self, *, generation_index: int, living: bool
    ) -> CivilizationOwnerInventory:
        """Return a metadata-only inventory; never a checkpoint or raw ledger."""
        from simulation.civilization_owner_export import (
            owner_inventory_from_runtime,
        )

        def enabled(name: str) -> bool:
            if self._retired is not None:
                from simulation.retired_owners import RetiredOwnerRecord

                assert type(self._retired) is RetiredOwnerRecord
                return dict(self._retired.civilization_enabled).get(name, False)
            return getattr(getattr(self._loop, name, None), "value", None) == (
                "deterministic"
            )

        return owner_inventory_from_runtime(
            self.export_cultural_owner_state(
                generation_index=generation_index, living=living
            ),
            groups=self._group_formation,
            groups_enabled=enabled("_group_formation_mode"),
            concepts=self._institution_concepts,
            concepts_enabled=enabled("_institution_concept_mode"),
            offices=self._office_concepts,
            offices_enabled=enabled("_office_succession_mode"),
            decay=self._institutional_decay,
            decay_enabled=enabled("_institutional_decay_mode"),
        )

    def export_resilience_owner_keys(self, *, body_id: str, living: bool) -> object:
        """Project allowlisted institution/knowledge keys for resilience capture.

        Proven dead owners must not call this exporter. Lane states are ``off``,
        ``complete`` (including fresh-empty), or ``unsupported``.
        """

        from agents.cognition.institution_concepts import (
            InstitutionConceptLedger,
            InstitutionConceptStatus,
        )
        from agents.cognition.practical_knowledge import PracticalKnowledgeLedger
        from simulation.cultural_evidence import (
            CULTURAL_EVIDENCE_BASIS_FRESH_EMPTY,
            CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE,
            CULTURAL_EVIDENCE_COVERAGE_COMPLETE,
            CULTURAL_EVIDENCE_COVERAGE_DISABLED,
            CULTURAL_EVIDENCE_COVERAGE_MISSING,
        )
        from simulation.resilience_evidence import (
            OwnerLaneState,
            ResilienceOwnerKeys,
        )

        if type(living) is not bool:
            raise TypeError("living must be bool")
        if type(body_id) is not str or not body_id:
            raise TypeError("body_id must be a non-empty str")

        def institution_enabled() -> bool:
            if self._retired is not None:
                from simulation.retired_owners import RetiredOwnerRecord

                assert type(self._retired) is RetiredOwnerRecord
                return dict(self._retired.civilization_enabled).get(
                    "_institution_concept_mode", False
                )
            return (
                getattr(
                    getattr(self._loop, "_institution_concept_mode", None),
                    "value",
                    None,
                )
                == "deterministic"
            )

        knowledge_export = self._cultural_channel_export(
            CULTURAL_EVIDENCE_CHANNEL_PRACTICAL_KNOWLEDGE
        )
        if knowledge_export.coverage == CULTURAL_EVIDENCE_COVERAGE_DISABLED:
            knowledge_state = OwnerLaneState.OFF
            active_keys: tuple[str, ...] = ()
        elif knowledge_export.coverage == CULTURAL_EVIDENCE_COVERAGE_MISSING:
            knowledge_state = OwnerLaneState.UNSUPPORTED
            active_keys = ()
        elif knowledge_export.coverage == CULTURAL_EVIDENCE_COVERAGE_COMPLETE:
            knowledge_state = OwnerLaneState.COMPLETE
            ledger = knowledge_export.ledger
            if ledger is None:
                if knowledge_export.basis != CULTURAL_EVIDENCE_BASIS_FRESH_EMPTY:
                    knowledge_state = OwnerLaneState.UNSUPPORTED
                    active_keys = ()
                else:
                    active_keys = ()
            else:
                if type(ledger) is not PracticalKnowledgeLedger:
                    raise TypeError(
                        "practical_knowledge must be PracticalKnowledgeLedger"
                    )
                if ledger.owner_id != self._agent.agent_id:
                    raise ValueError("practical_knowledge_owner_mismatch")
                active_keys = tuple(
                    sorted(
                        {entry.content_key for entry in ledger.entries if entry.active}
                    )
                )
        else:
            knowledge_state = OwnerLaneState.UNSUPPORTED
            active_keys = ()

        if not institution_enabled():
            institution_state = OwnerLaneState.OFF
            concept_ids: tuple[str, ...] = ()
        else:
            concepts = self._institution_concepts
            if concepts is None:
                # Fresh-empty only before the first executed update.
                if len(self._processed_invocations) == 0:
                    institution_state = OwnerLaneState.COMPLETE
                    concept_ids = ()
                else:
                    institution_state = OwnerLaneState.UNSUPPORTED
                    concept_ids = ()
            else:
                if type(concepts) is not InstitutionConceptLedger:
                    raise TypeError(
                        "institution_concepts must be InstitutionConceptLedger"
                    )
                if concepts.owner_id != self._agent.agent_id:
                    raise ValueError("institution_concepts_owner_mismatch")
                institution_state = OwnerLaneState.COMPLETE
                concept_ids = tuple(
                    sorted(
                        concept.concept_id
                        for concept in concepts.concepts
                        if concept.status is InstitutionConceptStatus.RECOGNIZED
                    )
                )

        return ResilienceOwnerKeys(
            agent_id=self._agent.agent_id.value,
            body_id=body_id,
            living=living,
            institution_state=institution_state,
            knowledge_state=knowledge_state,
            recognized_concept_ids=concept_ids,
            active_content_keys=active_keys,
        )

    def export_cultural_narratives(self) -> object | None:
        """Return this owner's carried narrative ledger, or None when off."""
        ledger = self._cultural_narratives
        if ledger is None:
            _LOG.debug(
                "cultural_narratives_export agent_id=%s present=%s",
                self._agent.agent_id.value,
                False,
            )
            return None
        variants = getattr(ledger, "variants", ())
        _LOG.debug(
            "cultural_narratives_export agent_id=%s present=%s variant_count=%s "
            "witness_count=%s record_count=%s transition_count=%s",
            self._agent.agent_id.value,
            True,
            len(variants),
            sum(len(getattr(item, "source_witnesses", ())) for item in variants),
            sum(len(getattr(item, "record_refs", ())) for item in variants),
            sum(len(getattr(item, "transitions", ())) for item in variants),
        )
        return ledger

    def export_reflection_audits(self) -> tuple[object, ...]:
        return tuple(self._reflection_audits)

    def export_world_model_audits(self) -> tuple[object, ...]:
        return tuple(self._world_model_audits)

    def bind_developmental_entity_learning_rates(
        self, rates_by_entity: object | None
    ) -> None:
        """Forward tick-scoped objective learning rates into the cognitive loop."""
        binder = getattr(self._loop, "bind_developmental_entity_learning_rates", None)
        if callable(binder):
            binder(rates_by_entity)

    def export_developmental_acquisition_audits(self) -> tuple[object, ...]:
        """Harvest metadata-only developmental acquisition audits."""
        return tuple(self._developmental_audits)

    def export_mentorship_audits(self) -> tuple[object, ...]:
        """Harvest metadata-only mentorship audits."""
        return tuple(self._mentorship_audits)

    def export_cultural_feature_audits(self) -> tuple[object, ...]:
        """Harvest metadata-only cultural feature audits."""
        return tuple(self._cultural_feature_audits)

    def export_practical_knowledge_audits(self) -> tuple[object, ...]:
        """Harvest metadata-only practical-knowledge audits."""
        return tuple(self._practical_knowledge_audits)

    def export_mind_audits(self) -> tuple[object, ...]:
        return tuple(self._mind_audits)

    def export_prospective_audits(self) -> tuple[object, ...]:
        return tuple(self._prospective_audits)

    def export_cognitive_budget_audits(self) -> tuple[object, ...]:
        return tuple(self._cognitive_budget_audits)

    def export_counterfactual_audits(self) -> tuple[object, ...]:
        return tuple(self._counterfactual_audits)

    def export_communication_intent_audits(self) -> tuple[object, ...]:
        return tuple(self._communication_intent_audits)

    def _commit_communication_intent(self, result: object, tick: int) -> None:
        """Copy one hidden intent onto the run audit after a successful finalize."""
        from agents.cognition.communication_strategy import (
            CommunicationIntent,
            CommunicationIntentAudit,
        )

        owner = self._agent.agent_id
        intent = getattr(result, "communication_intent", None)
        if intent is None:
            _LOG.debug(
                "communication_intent_audit_skipped owner_id=%s tick=%s "
                "audit_present=%s strategy=%s",
                owner.value,
                tick,
                False,
                "none",
            )
            return
        if type(intent) is not CommunicationIntent:
            raise TypeError("communication_intent must be CommunicationIntent")
        if intent.owner_id != owner:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=owner.value,
            )
        stored = getattr(result, "communication_intent_audit", None)
        if type(stored) is CommunicationIntentAudit:
            audit = stored
        else:
            audit = CommunicationIntentAudit(
                intent_id=intent.intent_id,
                owner_id=intent.owner_id,
                recipient_id=intent.recipient_id,
                tick=intent.tick,
                strategy=intent.strategy,
                stance=intent.stance,
                divergence=intent.divergence,
                source_basis=intent.source_basis,
                source_confidence=intent.source_confidence,
                source_atom_tokens=intent.source_atom_tokens,
                cited_event_id=intent.cited_event_id,
                factor_codes=intent.factor_codes,
                delivered=intent.delivered,
                fallback_used=False,
            )
        self._communication_intent_audits.append(audit)
        _LOG.debug(
            "communication_intent_audit_committed owner_id=%s tick=%s "
            "audit_present=%s strategy=%s stance=%s",
            owner.value,
            tick,
            True,
            intent.strategy.value,
            intent.stance.value,
        )

    def _commit_counterfactual_audit(self, tick: int) -> None:
        reader = getattr(self._loop, "last_counterfactual_audit", None)
        if not callable(reader):
            return
        audit = reader(owner_id=self._agent.agent_id, tick=tick)
        if audit is None:
            return
        self._counterfactual_audits.append(audit)
        _LOG.debug(
            "counterfactual_audit owner_id=%s tick=%s scenario_count=%s "
            "regret_count=%s fallback_used=%s",
            self._agent.agent_id.value,
            tick,
            audit.scenario_count,
            audit.regret_count,
            audit.fallback_used,
        )

    def _record_reflection_application(
        self, pending: PendingRuntimeFinalization
    ) -> None:
        """Move the cursor only after a pass is applied. Journal stays separate."""

        from agents.cognition.reflection import (
            ReflectionCursor,
            ReflectionPlan,
            commit_reflection_cursor,
            log_reflection_aborted,
            log_reflection_applied,
            reflection_operation_ids,
        )

        plan = pending.loop_result.reflection
        if type(plan) is not ReflectionPlan:
            return
        operation_ids = reflection_operation_ids(plan)
        applied = self._applied_reflection_operation_ids
        if operation_ids and all(item in applied for item in operation_ids):
            return
        applied.update(operation_ids)
        cursor = self._reflection_cursor
        if type(cursor) is not ReflectionCursor:
            cursor = ReflectionCursor(owner_id=self._agent.agent_id)
        try:
            self._reflection_cursor = commit_reflection_cursor(
                cursor,
                tick=pending.tick,
                acknowledged_goal_ids=plan.acknowledged_goal_ids,
            )
        except (TypeError, ValueError):
            log_reflection_aborted(
                owner_id=self._agent.agent_id.value,
                tick=pending.tick,
                reason_code="schema_invalid",
            )
            raise
        self._reflection_audits.append(plan.audit)
        log_reflection_applied(plan)


def _classify_identity_results(
    requests: Sequence[object],
    reader: object | None,
) -> tuple[int, int, int]:
    from memory.belief_formation import belief_id_for_claim, revision_id_for
    from memory.beliefs import BeliefRevisionRequest, SemanticBeliefHistory

    history_fn = getattr(reader, "history", None)
    if not callable(history_fn):
        return 0, 0, 0
    created = 0
    revised = 0
    for request in requests:
        if type(request) is not BeliefRevisionRequest:
            continue
        belief_id = request.belief_id or belief_id_for_claim(
            owner_id=request.owner_id, claim=request.claim
        )
        history = history_fn(belief_id)
        if type(history) is not SemanticBeliefHistory:
            continue
        for revision in history.revisions:
            expected = revision_id_for(
                belief_id=revision.belief_id,
                ordinal=revision.ordinal,
                logical_tick=revision.logical_tick,
                claim=revision.claim,
                operation_id=request.operation_id,
            )
            if revision.revision_id != expected:
                continue
            if revision.ordinal == 0:
                created += 1
            else:
                revised += 1
            break
    return created, revised, 0


def _extend_identity_revisions(
    identity_revisions: Sequence[object],
    *,
    agent_id: AgentId,
    tick: int,
    invocation_id: str,
    belief_revisions: list[BeliefRevisionRequest],
    applied: set[str] | None = None,
) -> None:
    from memory.beliefs import BeliefRevisionRequest

    already = set() if applied is None else applied
    seen = {
        item.operation_id
        for item in belief_revisions
        if type(item) is BeliefRevisionRequest
    }
    skipped = 0
    for request in identity_revisions:
        if type(request) is not BeliefRevisionRequest:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.INVALID_UPDATE,
                agent_id=agent_id.value,
                invocation_id=invocation_id,
                tick=tick,
            )
        if request.owner_id != agent_id:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=agent_id.value,
                invocation_id=invocation_id,
                tick=tick,
            )
        if request.operation_id in already or request.operation_id in seen:
            if request.operation_id in already:
                skipped += 1
            continue
        belief_revisions.append(request)
        seen.add(request.operation_id)
    if skipped:
        _LOG.debug(
            "identity_apply_skipped_idempotent",
            extra={"tick": tick, "skipped_count": skipped},
        )


def _extend_consolidation_writes(
    plan: object | None,
    *,
    writes: list[MemoryTrace],
    belief_revisions: list[BeliefRevisionRequest],
    relationship_revisions: list[RelationshipRevisionRequest],
) -> None:
    if plan is None:
        return
    from agents.cognition.consolidation import OfflineConsolidationPlan

    if type(plan) is not OfflineConsolidationPlan:
        return
    writes.extend(plan.selection.derived_traces)
    belief_revisions.extend(plan.belief_revisions)
    relationship_revisions.extend(plan.relationship_revisions)


def _consolidation_goal_intents(
    loop_result: CognitiveLoopResult,
) -> tuple[GoalTransitionIntent, ...]:
    plan = loop_result.offline_consolidation
    if plan is None:
        return ()
    from agents.cognition.consolidation import OfflineConsolidationPlan

    if type(plan) is not OfflineConsolidationPlan:
        return ()
    return plan.goal_intents


def _extend_reflection_writes(
    plan: object | None,
    *,
    belief_revisions: list[BeliefRevisionRequest],
    relationship_revisions: list[RelationshipRevisionRequest],
    applied: set[str],
) -> None:
    if plan is None:
        return
    from agents.cognition.reflection import ReflectionPlan, without_applied_operations

    if type(plan) is not ReflectionPlan:
        return
    filtered = without_applied_operations(plan, applied)
    belief_revisions.extend(filtered.belief_revisions)
    relationship_revisions.extend(filtered.relationship_revisions)


def _reflection_goal_intents(
    loop_result: CognitiveLoopResult,
    applied: set[str],
) -> tuple[GoalTransitionIntent, ...]:
    plan = loop_result.reflection
    if plan is None:
        return ()
    from agents.cognition.reflection import ReflectionPlan, without_applied_operations

    if type(plan) is not ReflectionPlan:
        return ()
    return without_applied_operations(plan, applied).goal_intents


def _goal_board_intents(
    loop_result: CognitiveLoopResult,
) -> tuple[GoalTransitionIntent, ...]:
    """Extract GoalBoard transition intents from GOAL_MANAGEMENT boundaries."""
    intents: list[GoalTransitionIntent] = []
    for record in loop_result.boundary_records:
        if record.component_kind is not ComponentKind.GOAL_MANAGEMENT:
            continue
        board = record.output_artifact
        if type(board) is not GoalBoard:
            continue
        intents.extend(board.transition_intents)
    return tuple(intents)


def _emotional_state_from_result(
    loop_result: CognitiveLoopResult,
) -> AgentEmotionalState | None:
    """Extract post-update emotional state from EMOTIONAL_STATE boundaries."""
    for record in loop_result.boundary_records:
        if record.component_kind is not ComponentKind.EMOTIONAL_STATE:
            continue
        evaluation = record.output_artifact
        if type(evaluation) is not EmotionalStateEvaluation:
            continue
        return evaluation.state
    return None


def _intent_reason_to_receipt_code(
    reason: GoalTransitionIntentReason,
) -> GoalTransitionReasonCode:
    """Map subjective intent reasons onto revision receipt reason codes."""
    if reason is GoalTransitionIntentReason.FAILED:
        return GoalTransitionReasonCode.FAILED
    if reason is GoalTransitionIntentReason.SUSPENDED:
        return GoalTransitionReasonCode.SUSPENDED
    if reason is GoalTransitionIntentReason.RESUMED:
        return GoalTransitionReasonCode.RESUMED
    if reason is GoalTransitionIntentReason.ABANDONED:
        return GoalTransitionReasonCode.ABANDONED
    if reason is GoalTransitionIntentReason.DECOMPOSED:
        return GoalTransitionReasonCode.DECOMPOSED
    if reason is GoalTransitionIntentReason.REVISED:
        return GoalTransitionReasonCode.REVISED
    if reason is GoalTransitionIntentReason.ADOPTED:
        return GoalTransitionReasonCode.REVISED
    # PROGRESS_UPDATED / FOCUS_SELECTED are subjective revisions without a
    # dedicated objective receipt code.
    return GoalTransitionReasonCode.REVISED


def _is_dead_self(observation: Observation) -> bool:
    self_body = observation.self_body
    return self_body is not None and self_body.life_status is LifeStatus.DEAD


def _candidate_digest(value: object, *, v6: bool, v7: bool = False) -> str:
    """Fixed-order digest of present subjective candidates.

    ``v6`` includes the medical sidecar and treats measurement as an
    independent candidate; ``v7`` appends the commons sidecar after medical.
    Legacy versions preserve their exact historical nesting so existing
    pending bytes stay stable.
    """
    from typing import cast

    digest = ""
    replication = getattr(value, "replication_ledger", None)
    experiment = getattr(value, "experiment_ledger", None)
    measurement = getattr(value, "measurement_ledger", None)
    if replication is not None and experiment is not None:
        from agents.cognition.experimentation import ExperimentLedger
        from agents.cognition.replication import ReplicationLedger
        from simulation.replication_checkpoint import (
            replication_state_digest,
            scientific_experiment_state_digest,
        )

        digest = (
            replication_state_digest(cast(ReplicationLedger, replication))
            + ":"
            + scientific_experiment_state_digest(cast(ExperimentLedger, experiment))
        )
        if measurement is not None:
            from agents.cognition.measurement import MeasurementLedger
            from simulation.measurement_checkpoint import (
                measurement_state_digest,
            )

            digest += ":" + measurement_state_digest(
                cast(MeasurementLedger, measurement)
            )
    elif v6 and measurement is not None:
        from agents.cognition.measurement import MeasurementLedger
        from simulation.measurement_checkpoint import measurement_state_digest

        digest += ":" + measurement_state_digest(cast(MeasurementLedger, measurement))
    scientific_model = getattr(value, "scientific_model_ledger", None)
    if scientific_model is not None:
        from agents.cognition.scientific_models import ScientificModelLedger
        from simulation.scientific_model_checkpoint import (
            scientific_model_state_digest,
        )

        digest += ":" + scientific_model_state_digest(
            cast(ScientificModelLedger, scientific_model)
        )
    competing = getattr(value, "competing_theory_ledger", None)
    if competing is not None:
        from agents.cognition.competing_theories import CompetingTheoryLedger
        from simulation.competing_theory_checkpoint import (
            competing_theory_state_digest,
        )

        digest += ":" + competing_theory_state_digest(
            cast(CompetingTheoryLedger, competing)
        )
    if v6:
        medical = getattr(value, "medical_belief_ledger", None)
        if medical is not None:
            from agents.cognition.medical_beliefs import MedicalBeliefLedger
            from simulation.medical_beliefs_checkpoint import (
                medical_beliefs_state_digest,
            )

            digest += ":" + medical_beliefs_state_digest(
                cast(MedicalBeliefLedger, medical)
            )
    if v7:
        commons = getattr(value, "commons_governance_ledger", None)
        if commons is not None:
            from agents.cognition.commons_governance import CommonsLedger
            from simulation.commons_governance_checkpoint import (
                commons_governance_state_digest,
            )

            digest += ":" + commons_governance_state_digest(
                cast(CommonsLedger, commons)
            )
    return digest


def _v6_candidate_digest(command: object) -> str:
    """Recompute the v6 candidate digest from a recovered finalization command."""
    return _candidate_digest(command, v6=True)


def _v7_candidate_digest(command: object) -> str:
    """Shared v7 candidate digest for bind/write and recover/read paths."""
    return _candidate_digest(command, v6=True, v7=True)


def _pending_integrity_hash(
    *,
    invocation_id: str,
    tick: int,
    command_kind: str,
    next_status: str,
    revision_hint: int,
    candidate_digest: str = "",
) -> str:
    material = (
        f"{invocation_id}|{tick}|{command_kind}|{next_status}|{revision_hint}"
    ).encode()
    if candidate_digest:
        material += b"|" + candidate_digest.encode("ascii")
    return hashlib.sha256(material).hexdigest()


def _prevalidate_updates(
    agent_id: AgentId,
    intents: Sequence[MemoryUpdateIntent],
    *,
    observation: Observation,
) -> None:
    for intent in intents:
        if type(intent) is not MemoryUpdateIntent:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.INVALID_UPDATE,
                agent_id=agent_id.value,
            )
        if intent.owner_id != agent_id:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.OWNERSHIP,
                agent_id=agent_id.value,
            )
        if intent.kind is MemoryUpdateKind.WRITE_MEMORY:
            if type(intent.memory) is not MemoryTrace:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                )
            if intent.memory.owner_id != agent_id:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=agent_id.value,
                )
            if intent.memory.created_tick != observation.tick:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                )
            if intent.memory.world_revision != observation.revision:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                )
        elif intent.kind is MemoryUpdateKind.WRITE_BELIEF:
            if type(intent.belief) is not Belief:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                )
        elif intent.kind is MemoryUpdateKind.REVISE_SEMANTIC_BELIEF:
            from memory.beliefs import BeliefRevisionRequest

            if type(intent.belief_revision) is not BeliefRevisionRequest:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                )
            if intent.belief_revision.owner_id != agent_id:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=agent_id.value,
                )
            if intent.belief_revision.logical_tick != observation.tick:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                )
        elif intent.kind is MemoryUpdateKind.REVISE_RELATIONSHIP:
            from social.relationships import RelationshipRevisionRequest

            if type(intent.relationship_revision) is not RelationshipRevisionRequest:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                )
            if intent.relationship_revision.source_id != agent_id:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.OWNERSHIP,
                    agent_id=agent_id.value,
                )
            if intent.relationship_revision.logical_tick != observation.tick:
                raise AgentRuntimeError(
                    AgentRuntimeErrorCode.INVALID_UPDATE,
                    agent_id=agent_id.value,
                )
        else:
            raise AgentRuntimeError(
                AgentRuntimeErrorCode.INVALID_UPDATE,
                agent_id=agent_id.value,
            )
