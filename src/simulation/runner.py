"""Configuration-driven simulation runner construction and lifecycle ownership.

``SimulationRunner.from_config`` builds world, agents, cognition, and runtime
services from an immutable runner specification plus narrow injected factories.
It never imports environment settings, SQLAlchemy adapters, or API code.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, fields, replace
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Final, Protocol, TypedDict, cast

if TYPE_CHECKING:
    from simulation.ideology_belief_evidence import (
        BeliefThemeCodebook,
        IdeologyBeliefBoundary,
    )
    from simulation.new_agent_initialization import BlankSlateStoreCounts
    from simulation.religion_like_evidence import (
        ReligionLikeBoundary,
        ReligionLikeStudy,
    )
    from world.lifecycle import AgentLifecycleRecord

from agents.cognition.communication_strategy import (
    default_communication_strategy_policy,
)
from agents.cognition.competence import CompetenceBeliefPolicy
from agents.cognition.configuration import (
    CognitionCommunicationStrategyMode,
    CognitionConsolidationMode,
    CognitionCounterfactualMode,
    CognitionDriveOverride,
    CognitionEmotionalStateMode,
    CognitionIdentityMode,
    CognitionImaginationMode,
    CognitionLoopConfig,
    CognitionMemoryMode,
    CognitionMortalityAppraisalMode,
    CognitionProspectiveMode,
    CognitionReflectionMode,
    CognitionReputationMode,
    CognitionSkillLearningMode,
    CognitionTeachingInteractionMode,
    CognitionTheoryOfMindMode,
    CognitionWorldModelMode,
    build_cognitive_loop,
)
from agents.cognition.counterfactual import default_counterfactual_policy
from agents.cognition.memory import ReferenceMemoryRetriever, ScopedMemoryRetriever
from agents.cognition.models import ComponentKind
from agents.cognition.prospective import default_prospective_policy
from agents.cognition.reconstruction import LLMMemoryReconstructor
from agents.cognition.reflection import default_reflection_policy
from agents.cognition.reputation import default_reputation_policy
from agents.cognition.routine_policies import (
    RoutineAttempt,
    RoutineContext,
    RoutineDirective,
    RoutineOutcomeKind,
    RoutineOwnerState,
    RoutineWakeCue,
    build_routine_context,
    classify_attempt_outcome,
    empty_routine_state,
    has_relevant_routine,
    record_attempt_outcome,
    screen_observation,
)
from agents.cognition.theory_of_mind import default_theory_of_mind_policy
from agents.cognition.world_model import default_world_model_policy
from agents.models import Agent, AgentId, Goal, GoalStatus
from llm.factory import (
    DeterministicFakeLLMProvider,
    DisabledLLMProvider,
    ProviderAdapterKind,
    ProviderFactoryConfig,
    create_llm_provider,
)
from llm.models import ProviderDefaults
from llm.recording import (
    LookupMode,
    RecordingMode,
    create_filesystem_recording_store,
    wrap_recording_provider,
)
from llm.replay_guard import ReplayIntegrityGuard
from llm.routing import CognitiveModelTask, ModelRouter
from memory.belief_service import InMemorySemanticBeliefService
from memory.contracts import MemoryReconstructor, MemoryService, SemanticBeliefService
from memory.models import (
    BeliefStore,
    MemoryReconstructionPolicy,
    MemoryRunId,
    MemoryScope,
    MemoryScoreWeights,
    MemoryScoringPolicy,
    MemoryStore,
    MemoryTrace,
)
from memory.reconstruction import DeterministicMemoryReconstructor
from memory.service import InMemoryMemoryService
from simulation.agent_runtime import (
    AgentRuntime,
    AgentRuntimeError,
    AgentRuntimeStatus,
    PendingRuntimeFinalization,
    PreparedObservation,
)
from simulation.bootstrap import (
    AgentRegistration,
    RegistrationTranslator,
    WorldBootstrap,
    build_initial_ecological_resources,
    registration_translator,
)
from simulation.bootstrap import (
    disease_bootstrap_state as build_disease_bootstrap_state,
)
from simulation.civilization_boundaries import (
    CivilizationCaptureCoordinator,
    CivilizationCaptureSink,
    CivilizationRunnerCaptureStatus,
)
from simulation.civilization_capture import (
    CivilizationOwnerInventory,
    recover_civilization_events,
)
from simulation.clock import Tick
from simulation.cognition_trace import (
    CognitionTraceRepository,
    select_cognition_trace_repository,
)
from simulation.cognitive_lod_evidence import (
    MAX_COGNITIVE_LOD_REPORT_OWNER_ROWS,
    CognitiveLodCaptureQuotaExceeded,
    CognitiveLodCoverage,
    CognitiveLodFinalizedTick,
    CognitiveLodOwnerRow,
    CognitiveLodSink,
)
from simulation.commons_governance_evidence import (
    CommonsGovernanceBoundarySink,
    CommonsGovernanceConsiderationDelta,
    CommonsGovernanceOwnerDelta,
    CommonsGovernanceProposalHead,
    CommonsGovernanceTransitionDelta,
    boundary_from_tick_result,
)
from simulation.commons_governance_evidence import (
    CommonsGovernanceCaptureStatus as CommonsGovernanceRunnerCaptureStatus,
)
from simulation.compatibility import V4_OWNED_CAPABILITY_FLAGS
from simulation.cultural_evidence import (
    CulturalBoundaryExport,
    CulturalBoundarySink,
    CulturalCaptureStatus,
)
from simulation.engine import (
    WorldEngine,
    objective_skill_policy,
    teaching_interaction_policy,
)
from simulation.event_driven_cognition import (
    EventDrivenCognitionCheckpoint,
    OwnerWakeState,
    WakeReason,
    plan_owner_wake,
)
from simulation.fork_checkpoint import (
    AgentRuntimeForkState,
    ForkCheckpointError,
    RunnerForkCheckpoint,
)
from simulation.generational_models import (
    BoundaryEventFact,
    ExperimentCriterionEvaluationStatus,
    ExperimentCriterionIdentity,
    GenerationalBoundary,
    PopulationProgress,
    StopEvidence,
)
from simulation.generational_progress import (
    PopulationProgressAccumulator,
    build_population_progress,
    evaluate_generational_stops,
)
from simulation.hierarchical_scheduler import (
    MAX_SCHEDULER_DECISION_ROWS,
    SchedulerDispatchClass,
    SchedulerOwnerDecision,
    SchedulerReason,
    SchedulerTickDecision,
    routine_wake_reason,
    validate_scheduler_tick_decision,
)
from simulation.identifiers import derive_run_id
from simulation.journal import hash_snapshot
from simulation.lifecycle import (
    ActionResolution,
    ActionResolutionStatus,
    ActionSubmission,
    TickResult,
)
from simulation.models import DERIVATION_VERSION_V3, RunId, SimulationRunConfig
from simulation.persistence import (
    LEGACY_PENDING_FINALIZATION_CODEC_VERSION,
    PROJECTOR_VERSION,
    CommitHash,
    PayloadHash,
    PendingFinalizationRecord,
    PendingFinalizationRepository,
    PendingFinalizationStatus,
    RunCreateRequest,
    ScientificEvidenceRepository,
    SimulationRunRepository,
    SnapshotExtensions,
    SnapshotId,
    TickJournalRepository,
    WorldSnapshot,
    checkpoint_schema_for_production,
)
from simulation.retired_owners import (
    RetiredOwnerBundle,
    RetiredOwnerRecord,
    RuntimeRetentionPolicy,
)
from simulation.run_control import (
    CachedCriterionDecision,
    FinalizationCommand,
    GenerationalBoundaryStage,
    GenerationalControlState,
    ResumeMode,
    RoutinePolicyCheckpoint,
    RunnerCrashInjected,
    RunnerCrashPoint,
    RunnerResumePlan,
    RunnerRuntimeCheckpoint,
    classify_resume_mode,
)
from simulation.runner_models import (
    _V2_CAPABILITY_FLAG_NAMES,
    RUNNER_SCHEMA_VERSION_V4,
    RUNNER_SCHEMA_VERSION_V5,
    RUNNER_SCHEMA_VERSION_V6,
    RUNNER_SCHEMA_VERSION_V7,
    RUNNER_SCHEMA_VERSION_V13,
    RUNNER_SCHEMA_VERSION_V22,
    AgentCognitionSpec,
    AgentRunnerSpec,
    CognitionCounters,
    CognitionFailurePolicy,
    DetachedObjectiveProjection,
    ExactReproducibilityMode,
    ExperimentalObservationSink,
    FinalizedTickReceipt,
    GoalEvaluationEvidence,
    GoalTransitionReceipt,
    MemoryMode,
    MortalityMode,
    ObservationDelivery,
    RecordingPolicy,
    RunnerAttemptReceipt,
    RunnerAttemptStatus,
    RunnerProviderSettings,
    RunnerStopReasonCode,
    SimulationRunnerConfig,
    SimulationRunnerResult,
    SkillAudit,
    SkillAuditSide,
    SkillLearningMode,
    TeachingAudit,
    TeachingAuditStore,
    TeachingInteractionMode,
    V2CapabilityFlags,
    build_detached_objective_projection,
    describe_runner_config,
    detach_action_resolution_evidence,
    evaluate_goals_after_finalization,
    schema_supports_explicit_new_agent_initialization,
)
from simulation.runner_serialization import (
    build_runner_diagnostics,
    decode_finalization_command,
    finalization_command_to_mapping,
    objective_projection_hash,
    runner_config_fingerprint,
    scheduler_schedule_fingerprint,
)
from simulation.service import DurableCommitAmbiguity, PersistentSimulationService
from simulation.subjective_state import (
    ForkCapableSubjectiveOwnerBundle,
    InMemorySubjectiveOwnerBundle,
    SubjectiveOwnerBundle,
    SubjectiveOwnerForkState,
    SubjectiveStateService,
)
from social.contracts import RelationshipService
from social.service import InMemoryRelationshipService
from world.actions import AgentCommand, require_agent_command
from world.identifiers import EntityId, WorldRevision
from world.observations import Observation

_LOG: Final[logging.Logger] = logging.getLogger("simulation.runner")
_DEFAULT_SCORING_POLICY_ID: Final[str] = "runner-default"
_DEFAULT_SCORING_POLICY_VERSION: Final[str] = "1"
_DEFAULT_RECONSTRUCTION_POLICY_ID: Final[str] = "runner-reconstruction"
_DEFAULT_RECONSTRUCTION_POLICY_VERSION: Final[str] = "1"

__all__ = [
    "AsyncCloseable",
    "BeliefServiceFactory",
    "MemoryServiceFactory",
    "ProviderCredentialResolver",
    "ProviderCredentials",
    "RecordingStoreSettings",
    "RelationshipServiceFactory",
    "RunnerConstructionError",
    "RunnerConstructionErrorCode",
    "RunnerDependencyFactories",
    "SimulationRunner",
    "SubjectiveBundleFactory",
    "recording_store_settings",
]

_LLM_ASSISTED_POLICIES: Final[frozenset[RecordingPolicy]] = frozenset(
    {
        RecordingPolicy.LIVE,
        RecordingPolicy.RECORD,
        RecordingPolicy.CACHE,
        RecordingPolicy.REPLAY,
    }
)
_RECORDING_STORE_POLICIES: Final[frozenset[RecordingPolicy]] = frozenset(
    {
        RecordingPolicy.RECORD,
        RecordingPolicy.CACHE,
        RecordingPolicy.REPLAY,
    }
)


class RunnerConstructionErrorCode(StrEnum):
    """Stable construction/cleanup failure codes (no payloads)."""

    INVALID_CONFIG = "invalid_config"
    OWNERSHIP = "ownership"
    FACTORY_FAILED = "factory_failed"
    PROVIDER_FAILED = "provider_failed"
    CLEANUP_FAILED = "cleanup_failed"
    DURABLE_UNSUPPORTED = "durable_unsupported"
    PARTIAL_CONSTRUCTION = "partial_construction"
    CAPABILITY_UNIMPLEMENTED = "capability_unimplemented"
    V4_PREREQUISITE_MISSING = "v4_prerequisite_missing"
    UNTRACKED_CUSTOM_PROVIDER = "untracked_custom_provider"
    FINALIZATION_RECOVERY_REQUIRED = "finalization_recovery_required"


class RunnerConstructionError(ValueError):
    """Fail-closed runner construction error with a stable reason code."""

    def __init__(
        self,
        code: RunnerConstructionErrorCode,
        *,
        stage: str | None = None,
    ) -> None:
        if type(code) is not RunnerConstructionErrorCode:
            raise TypeError("code must be RunnerConstructionErrorCode")
        self.code = code
        self.stage = stage
        parts = [f"code={code.value}"]
        if stage is not None:
            parts.append(f"stage={stage}")
        super().__init__(",".join(parts))

    def __repr__(self) -> str:
        return f"RunnerConstructionError({self})"


class AsyncCloseable(Protocol):
    """Minimal async resource lifecycle protocol for injected providers."""

    async def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class ProviderCredentials:
    """Resolved credential material. Never fingerprinted or persisted."""

    api_key: str | None = None
    base_url: str | None = None


@dataclass(frozen=True, slots=True)
class RecordingStoreSettings:
    """Composition-only recording store settings (never in provider JSON)."""

    root_dir: Path | str
    cache_namespace: str
    lookup_mode: LookupMode

    def __post_init__(self) -> None:
        if not isinstance(self.root_dir, (Path, str)):
            raise TypeError("root_dir must be Path or str")
        if not isinstance(self.cache_namespace, str) or not (
            self.cache_namespace.strip()
        ):
            raise ValueError("cache_namespace must be a non-blank string")
        if type(self.lookup_mode) is not LookupMode:
            raise TypeError("lookup_mode must be LookupMode")
        object.__setattr__(self, "cache_namespace", self.cache_namespace.strip())

    def __repr__(self) -> str:
        root_name = (
            self.root_dir.name
            if isinstance(self.root_dir, Path)
            else Path(self.root_dir).name
        )
        return (
            "RecordingStoreSettings("
            f"root_basename={root_name!r}, "
            f"namespace_chars={len(self.cache_namespace)}, "
            f"lookup_mode={self.lookup_mode.value!r})"
        )


def recording_store_settings(
    *,
    root_dir: Path | str,
    cache_namespace: str,
    lookup_mode: str,
) -> RecordingStoreSettings:
    """Build composition-only recording settings from CLI-safe strings."""
    if type(lookup_mode) is not str:
        raise TypeError("lookup_mode must be str")
    return RecordingStoreSettings(
        root_dir=root_dir,
        cache_namespace=cache_namespace,
        lookup_mode=LookupMode(lookup_mode),
    )


class ProviderCredentialResolver(Protocol):
    """Maps credential-free provider settings to secrets at construction."""

    def resolve(self, settings: RunnerProviderSettings) -> ProviderCredentials: ...


AsyncSleep = Callable[[float], Awaitable[None]]
MonotonicClock = Callable[[], float]


class MemoryServiceFactory(Protocol):
    """Injectable factory for owner-scoped episodic memory services."""

    def __call__(
        self,
        scope: MemoryScope,
        *,
        reconstructor: MemoryReconstructor | None = None,
    ) -> MemoryService: ...


class BeliefServiceFactory(Protocol):
    """Injectable factory for owner-scoped semantic belief services."""

    def __call__(self, scope: MemoryScope) -> SemanticBeliefService: ...


class RelationshipServiceFactory(Protocol):
    """Injectable factory for owner-scoped relationship services."""

    def __call__(self, owner_id: AgentId) -> RelationshipService: ...


class SubjectiveBundleFactory(Protocol):
    """Injectable factory for owner-scoped subjective bundles."""

    def __call__(
        self,
        scope: MemoryScope,
        *,
        memory_service: MemoryService,
        belief_service: SemanticBeliefService,
        relationship_service: RelationshipService,
    ) -> SubjectiveOwnerBundle: ...


class RunnerDependencyFactories:
    """Narrow injected factories for runner-owned resource construction.

    Defaults construct in-memory owner-scoped services and a deterministic-fake
    or disabled LLM provider. Durable persistence adapters are injected by
    composition roots via the protocol factories below.
    """

    __slots__ = (
        "_belief_factory",
        "_boundary_observer",
        "_bundle_factory",
        "_cognition_trace_repository",
        "_credential_resolver",
        "_criterion_factory",
        "_journal",
        "_llm_audit_sink",
        "_llm_max_concurrency",
        "_memory_factory",
        "_monotonic",
        "_pending_finalizations",
        "_provider_factory",
        "_recording_store",
        "_recording_usage_sink",
        "_relationship_factory",
        "_retention_policy",
        "_run_repository",
        "_scientific_evidence",
        "_sleep",
    )

    def __init__(
        self,
        *,
        credential_resolver: ProviderCredentialResolver | None = None,
        provider_factory: (
            Callable[
                [RunnerProviderSettings, ProviderCredentials],
                AsyncCloseable,
            ]
            | None
        ) = None,
        recording_store: RecordingStoreSettings | None = None,
        memory_factory: MemoryServiceFactory | None = None,
        belief_factory: BeliefServiceFactory | None = None,
        relationship_factory: RelationshipServiceFactory | None = None,
        bundle_factory: SubjectiveBundleFactory | None = None,
        sleep: AsyncSleep | None = None,
        monotonic: MonotonicClock | None = None,
        run_repository: SimulationRunRepository | None = None,
        journal: TickJournalRepository | None = None,
        pending_finalizations: PendingFinalizationRepository | None = None,
        cognition_trace_repository: CognitionTraceRepository | None = None,
        scientific_evidence: ScientificEvidenceRepository | None = None,
        criterion_factory: object | None = None,
        boundary_observer: object | None = None,
        recording_usage_sink: object | None = None,
        llm_audit_sink: object | None = None,
        llm_max_concurrency: int = 1,
        retention_policy: RuntimeRetentionPolicy | None = None,
    ) -> None:
        if (
            isinstance(llm_max_concurrency, bool)
            or type(llm_max_concurrency) is not int
            or llm_max_concurrency < 1
        ):
            raise ValueError("llm_max_concurrency must be >= 1")
        self._credential_resolver = credential_resolver
        self._provider_factory = provider_factory
        self._recording_store = recording_store
        self._memory_factory = memory_factory
        self._belief_factory = belief_factory
        self._relationship_factory = relationship_factory
        self._bundle_factory = bundle_factory
        self._sleep = sleep
        self._monotonic = monotonic
        self._run_repository = run_repository
        self._journal = journal
        self._pending_finalizations = pending_finalizations
        self._cognition_trace_repository = cognition_trace_repository
        self._scientific_evidence = scientific_evidence
        self._criterion_factory = criterion_factory
        self._boundary_observer = boundary_observer
        self._recording_usage_sink = recording_usage_sink
        if llm_audit_sink is not None and not callable(
            getattr(llm_audit_sink, "record", None)
        ):
            raise TypeError("llm_audit_sink must expose record")
        self._llm_audit_sink = llm_audit_sink
        self._llm_max_concurrency = llm_max_concurrency
        if retention_policy is None:
            retention_policy = RuntimeRetentionPolicy()
        if type(retention_policy) is not RuntimeRetentionPolicy:
            raise TypeError("retention_policy must be RuntimeRetentionPolicy")
        self._retention_policy = retention_policy

    @property
    def run_repository(self) -> SimulationRunRepository | None:
        return self._run_repository

    @property
    def journal(self) -> TickJournalRepository | None:
        return self._journal

    @property
    def pending_finalizations(self) -> PendingFinalizationRepository | None:
        return self._pending_finalizations

    @property
    def cognition_trace_repository(self) -> CognitionTraceRepository | None:
        return self._cognition_trace_repository

    @property
    def scientific_evidence(self) -> ScientificEvidenceRepository | None:
        return self._scientific_evidence

    @property
    def criterion_factory(self) -> object | None:
        return self._criterion_factory

    @property
    def boundary_observer(self) -> object | None:
        return self._boundary_observer

    @property
    def recording_usage_sink(self) -> object | None:
        return self._recording_usage_sink

    @property
    def llm_audit_sink(self) -> object | None:
        return self._llm_audit_sink

    @property
    def retention_policy(self) -> RuntimeRetentionPolicy:
        return self._retention_policy

    def _recording_usage_callback(
        self,
    ) -> Callable[[object], None] | None:
        sink = self._recording_usage_sink
        if sink is None:
            return None
        from llm.recording import ReplayConsumption
        from simulation.generational_control import RecordingUsageEvidence

        put_usage = getattr(sink, "put_usage", None)
        if not callable(put_usage):
            raise TypeError("recording_usage_sink must implement put_usage")

        def _on_replay(consumption: object) -> None:
            if not isinstance(consumption, ReplayConsumption):
                raise TypeError("replay consumption must be ReplayConsumption")
            put_usage(
                RecordingUsageEvidence(
                    agent_id=consumption.agent_id,
                    tick=consumption.tick,
                    component=consumption.component,
                    request_id=consumption.request_id,
                    lookup_mode=consumption.lookup_mode,
                    namespace=consumption.namespace,
                    cache_key=consumption.cache_key,
                    record_integrity_hash=consumption.record_integrity_hash,
                    prompt_identity={
                        key: value
                        for key, value in {
                            "name": consumption.prompt_name,
                            "version": consumption.prompt_version,
                            "digest": consumption.prompt_digest,
                        }.items()
                        if value is not None
                    },
                    response_schema_identity={
                        "qualname": consumption.schema_qualname,
                        "digest": consumption.schema_digest,
                    },
                )
            )

        return _on_replay

    def with_generational_control(
        self,
        *,
        boundary_observer: object | None,
        recording_usage_sink: object | None,
    ) -> RunnerDependencyFactories:
        """Clone factories with optional generational orchestration ports."""
        if recording_usage_sink is not None and self._provider_factory is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.UNTRACKED_CUSTOM_PROVIDER,
                stage="recording_usage",
            )
        return RunnerDependencyFactories(
            credential_resolver=self._credential_resolver,
            provider_factory=self._provider_factory,
            recording_store=self._recording_store,
            memory_factory=self._memory_factory,
            belief_factory=self._belief_factory,
            relationship_factory=self._relationship_factory,
            bundle_factory=self._bundle_factory,
            sleep=self._sleep,
            monotonic=self._monotonic,
            run_repository=self._run_repository,
            journal=self._journal,
            pending_finalizations=self._pending_finalizations,
            cognition_trace_repository=self._cognition_trace_repository,
            scientific_evidence=self._scientific_evidence,
            criterion_factory=self._criterion_factory,
            boundary_observer=boundary_observer,
            recording_usage_sink=recording_usage_sink,
            llm_audit_sink=self._llm_audit_sink,
            llm_max_concurrency=self._llm_max_concurrency,
            retention_policy=self._retention_policy,
        )

    def with_criterion_factory(
        self, criterion_factory: object | None
    ) -> RunnerDependencyFactories:
        """Clone factories with a trusted experiment criterion factory."""
        return RunnerDependencyFactories(
            credential_resolver=self._credential_resolver,
            provider_factory=self._provider_factory,
            recording_store=self._recording_store,
            memory_factory=self._memory_factory,
            belief_factory=self._belief_factory,
            relationship_factory=self._relationship_factory,
            bundle_factory=self._bundle_factory,
            sleep=self._sleep,
            monotonic=self._monotonic,
            run_repository=self._run_repository,
            journal=self._journal,
            pending_finalizations=self._pending_finalizations,
            cognition_trace_repository=self._cognition_trace_repository,
            scientific_evidence=self._scientific_evidence,
            criterion_factory=criterion_factory,
            boundary_observer=self._boundary_observer,
            recording_usage_sink=self._recording_usage_sink,
            llm_audit_sink=self._llm_audit_sink,
            llm_max_concurrency=self._llm_max_concurrency,
            retention_policy=self._retention_policy,
        )

    def resolve_credentials(
        self, settings: RunnerProviderSettings
    ) -> ProviderCredentials:
        if self._credential_resolver is not None:
            return self._credential_resolver.resolve(settings)
        return ProviderCredentials()

    def create_provider(
        self,
        settings: RunnerProviderSettings,
        credentials: ProviderCredentials,
        *,
        model_router: ModelRouter | None = None,
        integrity_guard: object | None = None,
    ) -> AsyncCloseable:
        if model_router is not None and self._provider_factory is not None:
            _LOG.error(
                "runner_provider_creation_failed reason=routed_custom_provider "
                "reason_code=untracked_custom_provider"
            )
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.UNTRACKED_CUSTOM_PROVIDER,
                stage="model_routing_custom_provider",
            )
        if self._provider_factory is not None:
            provider = self._provider_factory(settings, credentials)
        else:
            provider = _default_provider(
                settings,
                credentials,
                sleep=self._sleep,
                monotonic=self._monotonic,
                recording_store=self._recording_store,
                on_replay_consumed=self._recording_usage_callback(),
                model_router=model_router,
                integrity_guard=integrity_guard,
                llm_audit_sink=self._llm_audit_sink,
            )
        from llm.factory import wrap_llm_concurrency
        from llm.routing import RoutedSelectionProvider

        if model_router is not None:
            provider = RoutedSelectionProvider(provider, model_router)
        provider = cast(
            AsyncCloseable,
            wrap_llm_concurrency(
                provider, max_concurrency=self._llm_max_concurrency
            ),
        )
        if self._llm_audit_sink is not None and self._provider_factory is None:
            from llm.audit import (
                AuditedLLMProvider,
                LLMAuditDeclaredMode,
                LLMAuditSink,
            )

            if settings.recording_policy not in _RECORDING_STORE_POLICIES:
                declared = (
                    LLMAuditDeclaredMode.DETERMINISTIC_FAKE
                    if settings.recording_policy.value == "deterministic_fake"
                    else LLMAuditDeclaredMode.LIVE
                )
                provider = AuditedLLMProvider(
                    provider,
                    sink=cast(LLMAuditSink, self._llm_audit_sink),
                    declared_mode=declared,
                    adapter=settings.adapter_kind.value,
                    defaults=ProviderDefaults(temperature=settings.temperature),
                )
        return provider

    def create_memory_service(
        self,
        scope: MemoryScope,
        *,
        reconstructor: MemoryReconstructor | None = None,
    ) -> MemoryService:
        if self._memory_factory is not None:
            return self._memory_factory(scope, reconstructor=reconstructor)
        return InMemoryMemoryService(scope, reconstructor=reconstructor)

    def create_belief_service(self, scope: MemoryScope) -> SemanticBeliefService:
        if self._belief_factory is not None:
            return self._belief_factory(scope)
        return InMemorySemanticBeliefService(scope)

    def create_relationship_service(self, owner_id: AgentId) -> RelationshipService:
        if self._relationship_factory is not None:
            return self._relationship_factory(owner_id)
        return InMemoryRelationshipService(owner_id)

    def create_subjective_bundle(
        self,
        scope: MemoryScope,
        *,
        memory_service: MemoryService,
        belief_service: SemanticBeliefService,
        relationship_service: RelationshipService,
    ) -> SubjectiveOwnerBundle:
        if self._bundle_factory is not None:
            return self._bundle_factory(
                scope,
                memory_service=memory_service,
                belief_service=belief_service,
                relationship_service=relationship_service,
            )
        return InMemorySubjectiveOwnerBundle(
            scope,
            memory_service=memory_service,
            belief_service=belief_service,
            relationship_service=relationship_service,
        )


def _default_scoring_policy() -> MemoryScoringPolicy:
    return MemoryScoringPolicy(
        policy_id=_DEFAULT_SCORING_POLICY_ID,
        version=_DEFAULT_SCORING_POLICY_VERSION,
        weights=MemoryScoreWeights(recency=1.0, current_context_overlap=1.0),
    )


def _default_reconstruction_policy(
    *, allow_provider: bool
) -> MemoryReconstructionPolicy:
    return MemoryReconstructionPolicy(
        policy_id=_DEFAULT_RECONSTRUCTION_POLICY_ID,
        version=_DEFAULT_RECONSTRUCTION_POLICY_VERSION,
        allow_provider=allow_provider,
        reconsolidate=True,
    )


class _ChannelLoopOptions(TypedDict, total=False):
    """Closed opt-in arguments shared by initial and mid-run loop composition."""

    caregiving_cognition_mode: str | None
    care_action_policy: object | None
    developmental_learning_spec: object | None
    developmental_stage_learning_rates: object | None
    mentorship_spec: object | None
    cultural_features_spec: object | None
    generational_narratives_spec: object | None
    durable_records_active: bool
    knowledge_repositories_active: bool
    possession_succession_active: bool
    structured_commitments_active: bool
    max_open_interpretations: int | None
    commitment_horizon_ticks: int
    subjective_valuation_active: bool
    horizon_ticks: int
    max_bundle: int
    resource_exchange_profile_active: bool
    acceptance_window_ticks: int
    collective_projects_active: bool
    public_goods_active: bool
    knowledge_genealogy_spec: object | None
    knowledge_genealogy_seed_material: object | None
    bounded_experimentation_spec: object | None
    measurement_enabled: bool
    medical_beliefs_enabled: bool
    commons_governance_stock_ids: object
    overexploitation_inference_enabled: bool


def _channel_loop_kwargs(config: object) -> _ChannelLoopOptions:
    options: _ChannelLoopOptions = {}
    for factory in (
        _caregiving_loop_kwargs,
        _developmental_learning_loop_kwargs,
        _mentorship_loop_kwargs,
        _cultural_features_loop_kwargs,
        _generational_narratives_loop_kwargs,
        _durable_records_loop_kwargs,
        _knowledge_repositories_loop_kwargs,
        _possession_succession_loop_kwargs,
        _structured_commitments_loop_kwargs,
        _subjective_valuation_loop_kwargs,
        _resource_exchange_profile_loop_kwargs,
        _collective_projects_loop_kwargs,
        _public_goods_loop_kwargs,
        _knowledge_genealogy_loop_kwargs,
        _bounded_experimentation_loop_kwargs,
        _measurement_loop_kwargs,
        _medical_beliefs_loop_kwargs,
        _commons_governance_loop_kwargs,
        _overexploitation_inference_loop_kwargs,
    ):
        options.update(factory(config))
    return options


def _caregiving_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind caregiving cognition from dependency_care only (no AgentCognitionSpec)."""
    care = getattr(config, "dependency_care", None)
    if care is None:
        return {}
    mode = getattr(care, "caregiving_cognition_mode", "disabled")
    return {
        "caregiving_cognition_mode": mode,
        "care_action_policy": getattr(care, "care_action_policy", None),
    }


def _developmental_stage_learning_rates(config: object) -> dict[str, float]:
    """Extract stage_id → learning_rate_factor from population_lifecycle effects."""
    lifecycle = getattr(config, "population_lifecycle", None)
    if lifecycle is None:
        return {}
    effects = getattr(lifecycle, "stage_capability_effects", ()) or ()
    rates: dict[str, float] = {}
    for effect in effects:
        stage = getattr(effect, "stage_id", None)
        factor = getattr(effect, "learning_rate_factor", None)
        if stage is None or factor is None:
            continue
        stage_key = getattr(stage, "value", stage)
        if isinstance(stage_key, str):
            rates[stage_key] = float(factor)
    return rates


def _developmental_learning_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind developmental_learning channel (no AgentCognitionSpec enum)."""
    spec = getattr(config, "developmental_learning", None)
    if spec is None:
        return {}
    return {
        "developmental_learning_spec": spec,
        "developmental_stage_learning_rates": _developmental_stage_learning_rates(
            config
        ),
    }


def _mentorship_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind mentorship channel (no AgentCognitionSpec enum)."""
    spec = getattr(config, "mentorship", None)
    if spec is None:
        return {}
    return {"mentorship_spec": spec}


def _cultural_features_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind cultural_feature_provenance channel (no AgentCognitionSpec enum)."""
    spec = getattr(config, "cultural_feature_provenance", None)
    if spec is None:
        return {}
    return {"cultural_features_spec": spec}


def _generational_narratives_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind generational narratives (no AgentCognitionSpec enum)."""
    spec = getattr(config, "generational_narratives", None)
    if spec is None:
        return {}
    return {"generational_narratives_spec": spec}


def _durable_records_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind durable_records channel (no AgentCognitionSpec enum)."""
    return {
        "durable_records_active": getattr(config, "durable_records", None) is not None
    }


def _possession_succession_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind possession succession (no AgentCognitionSpec enum)."""
    return {
        "possession_succession_active": getattr(config, "possession_succession", None)
        is not None
    }


def _structured_commitments_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind structured commitments. The world context carries horizon only."""
    spec = getattr(config, "structured_commitments", None)
    if spec is None:
        _LOG.debug(
            "structured_commitments_loop_kwargs structured_commitments_active=%s",
            False,
        )
        return {
            "structured_commitments_active": False,
        }
    cap = spec.max_open_interpretations
    _LOG.debug(
        "structured_commitments_loop_kwargs structured_commitments_active=%s "
        "max_open_interpretations=%s",
        True,
        cap,
    )
    return {
        "structured_commitments_active": True,
        "max_open_interpretations": cap,
        "commitment_horizon_ticks": spec.horizon_ticks,
    }


def _subjective_valuation_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind private valuation. The world context carries horizon and bundle only."""
    spec = getattr(config, "subjective_valuation", None)
    if spec is None:
        _LOG.debug(
            "subjective_valuation_loop_kwargs subjective_valuation_active=%s",
            False,
        )
        return {"subjective_valuation_active": False}
    _LOG.debug(
        "subjective_valuation_loop_kwargs subjective_valuation_active=%s "
        "horizon_ticks=%s max_bundle=%s",
        True,
        spec.horizon_ticks,
        spec.max_bundle,
    )
    return {
        "subjective_valuation_active": True,
        "horizon_ticks": spec.horizon_ticks,
        "max_bundle": spec.max_bundle,
    }


def _collective_projects_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind the work-site channel. Idle ticks stay on the engine, not the agent."""
    spec = getattr(config, "collective_projects", None)
    active = spec is not None
    idle_ticks = 0 if spec is None else spec.idle_ticks
    _LOG.info(
        "collective_projects_active=%s idle_ticks=%s",
        active,
        idle_ticks,
    )
    return {"collective_projects_active": active}


def _public_goods_loop_kwargs(config: object) -> _ChannelLoopOptions:
    spec = getattr(config, "public_goods", None)
    active = spec is not None
    decay_millis = 0 if spec is None else spec.decay_millis
    _LOG.info(
        "public_goods_active=%s decay_millis=%s",
        active,
        decay_millis,
    )
    return {"public_goods_active": active}


def _resource_exchange_profile_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind acceptance memory. The window stays out of the world rule context."""
    spec = getattr(config, "resource_exchange_profile", None)
    if spec is None:
        _LOG.debug(
            "resource_exchange_profile_loop_kwargs resource_exchange_profile_active=%s",
            False,
        )
        return {"resource_exchange_profile_active": False}
    _LOG.debug(
        "resource_exchange_profile_loop_kwargs "
        "resource_exchange_profile_active=%s acceptance_window_ticks=%s",
        True,
        spec.acceptance_window_ticks,
    )
    return {
        "resource_exchange_profile_active": True,
        "acceptance_window_ticks": spec.acceptance_window_ticks,
    }


def _knowledge_repositories_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind knowledge_repositories channel (no AgentCognitionSpec enum)."""
    return {
        "knowledge_repositories_active": getattr(config, "knowledge_repositories", None)
        is not None
    }


def _knowledge_genealogy_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Bind knowledge_genealogy channel (spec object + seed material)."""
    spec = getattr(config, "knowledge_genealogy", None)
    if spec is None:
        return {}
    return {
        "knowledge_genealogy_spec": spec,
        "knowledge_genealogy_seed_material": getattr(config, "seed", None),
    }


def _bounded_experimentation_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Pass the experiment spec into the loop. Law rows stay on WorldEngine."""
    spec = getattr(config, "bounded_experimentation", None)
    if spec is None:
        return {}
    return {"bounded_experimentation_spec": spec}


def _measurement_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Enable the owner measurement channel only when a spec is present.

    The physical spec itself never reaches cognition; only this trusted flag does.
    """
    return {
        "measurement_enabled": getattr(config, "measurement_instruments", None)
        is not None
    }


def _medical_beliefs_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Enable owner medical beliefs only when the exact v59 spec is present."""
    return {
        "medical_beliefs_enabled": getattr(config, "medical_beliefs", None) is not None
    }


def _commons_governance_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Pass the v62 stock selector only when commons governance is configured.

    Owner-mode qualification remains inside ``CognitiveLoop`` so unqualified
    admitted owners receive the selector without mutable commons state.
    """
    spec = getattr(config, "commons_governance", None)
    if spec is None:
        return {}
    stock_ids = getattr(spec, "stock_ids", None)
    _LOG.debug(
        "commons_governance_loop_kwargs reason_code=stock_selector count=%s",
        0 if stock_ids is None else len(stock_ids),
    )
    return {"commons_governance_stock_ids": stock_ids}


def _overexploitation_inference_loop_kwargs(config: object) -> _ChannelLoopOptions:
    """Enable ephemeral owner pressure inference only for active v61 runs.

    Default-off: absent ``overexploitation`` keeps the boolean false. Built-in
    loops only; custom injected loops are unchanged.
    """
    return {
        "overexploitation_inference_enabled": getattr(config, "overexploitation", None)
        is not None
    }


def _generational_narrative_spec_digest(spec: object | None) -> str | None:
    """Stable digest of the run-level generational narrative spec."""
    if spec is None:
        return None
    payload = getattr(spec, "canonical_payload", None)
    if not callable(payload):
        raise TypeError("generational_narratives must provide canonical_payload()")
    material = "|".join(f"{key}={value}" for key, value in sorted(payload().items()))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _evidence_testimony_enabled(config: SimulationRunnerConfig) -> bool:
    """Derive evidence-testimony activation from the owned ``legal_disputes`` flag.

    V4-08 deepens the existing owner-scoped ``legal_disputes`` context. It adds
    no capability flag, runner schema, root field, or per-agent runner key, so
    activation is a pure function of that one flag.
    """

    enabled = config.v4_capability_flags.legal_disputes
    _LOG.debug(
        "evidence_testimony_seam enabled=%s runner_schema=%s",
        enabled,
        config.schema_version,
    )
    return enabled


def _cognition_config_for(
    spec: AgentCognitionSpec,
    *,
    mortality_mode: MortalityMode,
    capability_flags: V2CapabilityFlags,
    generational_narratives: object | None = None,
    organizations_enabled: bool = False,
    formal_rules_enabled: bool = False,
    science_enabled: bool = False,
    legal_disputes_enabled: bool = False,
    diplomacy_enabled: bool = False,
    organized_conflict_enabled: bool = False,
    supply_chains_active: bool = False,
    markets_enabled: bool = False,
    structured_commitments_active: bool = False,
    subjective_valuation_active: bool = False,
    durable_records_active: bool = False,
    regional_migration_mode: str | None = None,
    multi_polity_migration_enabled: bool = False,
    routed_tasks: frozenset[CognitiveModelTask] = frozenset(),
) -> CognitionLoopConfig:
    emotional_flag = capability_flags.short_term_emotional_state
    emotional_mode = (
        CognitionEmotionalStateMode.ENABLED
        if emotional_flag
        else CognitionEmotionalStateMode.PASSTHROUGH
    )
    _LOG.debug(
        "cognition_config_emotional_state_mode flag=%s mode=%s",
        emotional_flag,
        emotional_mode.value,
    )
    identity_flag = capability_flags.extended_self_model
    identity_mode = (
        CognitionIdentityMode.ENABLED
        if identity_flag
        else CognitionIdentityMode.PASSTHROUGH
    )
    _LOG.debug(
        "cognition_config_identity_mode flag=%s mode=%s",
        identity_flag,
        identity_mode.value,
    )
    world_model_flag = capability_flags.predictive_world_model
    world_model_mode = (
        CognitionWorldModelMode.ENABLED
        if world_model_flag
        else CognitionWorldModelMode.PASSTHROUGH
    )
    world_model_policy = default_world_model_policy(allow_provider=False)
    _LOG.debug(
        "cognition_config_world_model_mode flag=%s mode=%s policy_version=%s",
        world_model_flag,
        world_model_mode.value,
        world_model_policy.version,
    )
    mind_flag = capability_flags.advanced_social_inference
    mind_mode = (
        CognitionTheoryOfMindMode.ENABLED
        if mind_flag
        else CognitionTheoryOfMindMode.PASSTHROUGH
    )
    mind_policy = default_theory_of_mind_policy(
        allow_provider=(
            mind_mode is CognitionTheoryOfMindMode.ENABLED
            and CognitiveModelTask.ROUTINE_SOCIAL in routed_tasks
        )
    )
    _LOG.debug(
        "cognition_config_theory_of_mind_mode flag=%s mode=%s policy_version=%s",
        mind_flag,
        mind_mode.value,
        mind_policy.version,
    )
    reflection_mode = CognitionReflectionMode(spec.reflection_mode.value)
    reflection_policy = None
    if reflection_mode is not CognitionReflectionMode.DISABLED:
        reflection_policy = default_reflection_policy(
            allow_provider=reflection_mode is CognitionReflectionMode.LLM_ASSISTED
        )
    _LOG.debug(
        "cognition_config_reflection_mode mode=%s policy_version=%s",
        reflection_mode.value,
        None if reflection_policy is None else reflection_policy.version,
    )
    prospective_mode = CognitionProspectiveMode(spec.prospective_mode.value)
    prospective_policy = None
    if prospective_mode is not CognitionProspectiveMode.DISABLED:
        prospective_policy = default_prospective_policy(
            allow_provider=(prospective_mode is CognitionProspectiveMode.LLM_ASSISTED)
        )
    _LOG.debug(
        "cognition_config_prospective_mode mode=%s policy_version=%s",
        prospective_mode.value,
        None if prospective_policy is None else prospective_policy.version,
    )
    counterfactual_mode = CognitionCounterfactualMode(spec.counterfactual_mode.value)
    counterfactual_policy = None
    if counterfactual_mode is not CognitionCounterfactualMode.DISABLED:
        counterfactual_policy = default_counterfactual_policy(
            allow_provider=(
                counterfactual_mode is CognitionCounterfactualMode.LLM_ASSISTED
            )
        )
    _LOG.debug(
        "cognition_config_counterfactual_mode mode=%s policy_version=%s",
        counterfactual_mode.value,
        None if counterfactual_policy is None else counterfactual_policy.version,
    )
    strategy_mode = CognitionCommunicationStrategyMode(
        spec.communication_strategy_mode.value
    )
    strategy_policy = None
    if strategy_mode is CognitionCommunicationStrategyMode.DETERMINISTIC:
        strategy_policy = default_communication_strategy_policy()
    _LOG.debug(
        "cognition_config_communication_strategy_mode mode=%s policy_version=%s",
        strategy_mode.value,
        None if strategy_policy is None else strategy_policy.version,
    )
    reputation_mode = CognitionReputationMode(spec.reputation_mode.value)
    reputation_policy = None
    if reputation_mode is CognitionReputationMode.DETERMINISTIC:
        reputation_policy = default_reputation_policy()
    _LOG.debug(
        "cognition_config_reputation_mode mode=%s policy_version=%s",
        reputation_mode.value,
        None if reputation_policy is None else reputation_policy.version,
    )
    skill_mode = CognitionSkillLearningMode(spec.skill_learning_mode.value)
    belief_policy = None
    if skill_mode is CognitionSkillLearningMode.DETERMINISTIC:
        belief_policy = CompetenceBeliefPolicy(
            belief_practice_rate=spec.belief_practice_rate,
            belief_success_rate=spec.belief_success_rate,
            belief_failure_rate=spec.belief_failure_rate,
            belief_instruction_rate=spec.belief_instruction_rate,
            belief_observation_rate=spec.belief_observation_rate,
            belief_prior=spec.belief_prior,
            belief_action_weight=spec.belief_action_weight,
            allow_provider=False,
        )
    _LOG.debug(
        "cognition_config_skill_learning_mode mode=%s policy_version=%s",
        skill_mode.value,
        None if belief_policy is None else belief_policy.version,
    )
    from agents.cognition.borders import default_borders_policy
    from agents.cognition.configuration import (
        CognitionBordersMode,
        CognitionGroupFormationMode,
        CognitionMigrationDisplacementMode,
        CognitionTerritorialClaimMode,
    )
    from agents.cognition.group_formation import default_group_formation_policy
    from agents.cognition.migration_displacement import (
        default_migration_displacement_policy,
    )
    from agents.cognition.production import (
        ProductionKnowledgeMode as CognitionProductionKnowledgeMode,
    )
    from agents.cognition.teaching import TeachingClaimPolicy
    from agents.cognition.territorial import default_territorial_claim_policy

    teaching_mode = CognitionTeachingInteractionMode(
        spec.teaching_interaction_mode.value
    )
    teaching_policy = None
    teaching_policy_version = None
    if teaching_mode is CognitionTeachingInteractionMode.DETERMINISTIC:
        teaching_policy = TeachingClaimPolicy(
            belief_explain_rate=spec.belief_explain_rate,
            explain_low_below=spec.explain_low_below,
            explain_high_at=spec.explain_high_at,
            teaching_response_weight=spec.teaching_response_weight,
            belief_prior=spec.belief_prior,
            allow_provider=(CognitiveModelTask.ROUTINE_SOCIAL in routed_tasks),
        )
        teaching_policy_version = teaching_policy.version
    _LOG.debug(
        "cognition_config_teaching_mode mode=%s policy_version=%s",
        teaching_mode.value,
        teaching_policy_version,
    )
    territorial_mode = CognitionTerritorialClaimMode(spec.territorial_claim_mode.value)
    territorial_policy = None
    if territorial_mode is CognitionTerritorialClaimMode.DETERMINISTIC:
        territorial_policy = default_territorial_claim_policy()
    _LOG.debug(
        "cognition_config_territorial_claim_mode mode=%s policy_version=%s",
        territorial_mode.value,
        None if territorial_policy is None else territorial_policy.version,
    )
    borders_mode = (
        CognitionBordersMode.DETERMINISTIC
        if organizations_enabled
        and territorial_mode is CognitionTerritorialClaimMode.DETERMINISTIC
        else CognitionBordersMode.DISABLED
    )
    borders_policy = (
        default_borders_policy()
        if borders_mode is CognitionBordersMode.DETERMINISTIC
        else None
    )
    _LOG.debug(
        "cognition_config_borders_mode mode=%s policy_version=%s "
        "organizations=%s territorial_mode=%s",
        borders_mode.value,
        None if borders_policy is None else borders_policy.version,
        organizations_enabled,
        territorial_mode.value,
    )
    migration_displacement_mode = (
        CognitionMigrationDisplacementMode.DETERMINISTIC
        if organizations_enabled
        and multi_polity_migration_enabled
        and regional_migration_mode == "deterministic"
        else CognitionMigrationDisplacementMode.DISABLED
    )
    migration_displacement_policy = (
        default_migration_displacement_policy()
        if migration_displacement_mode
        is CognitionMigrationDisplacementMode.DETERMINISTIC
        else None
    )
    _LOG.debug(
        "cognition_config_migration_displacement_mode mode=%s policy_version=%s "
        "organizations=%s multi_polity_migration=%s regional_migration_mode=%s",
        migration_displacement_mode.value,
        (
            None
            if migration_displacement_policy is None
            else migration_displacement_policy.version
        ),
        organizations_enabled,
        multi_polity_migration_enabled,
        regional_migration_mode,
    )
    group_mode = CognitionGroupFormationMode(spec.group_formation_mode.value)
    group_policy = None
    if group_mode is CognitionGroupFormationMode.DETERMINISTIC:
        group_policy = default_group_formation_policy()
    _LOG.debug(
        "cognition_config_group_formation_mode mode=%s policy_version=%s",
        group_mode.value,
        None if group_policy is None else group_policy.version,
    )
    from agents.cognition.configuration import CognitionSocialNormMode
    from agents.cognition.social_norms import default_social_norm_policy

    norm_mode = CognitionSocialNormMode(spec.social_norm_mode.value)
    norm_policy = None
    if norm_mode is CognitionSocialNormMode.DETERMINISTIC:
        norm_policy = default_social_norm_policy()
    _LOG.debug(
        "cognition_config_social_norm_mode mode=%s policy_version=%s",
        norm_mode.value,
        None if norm_policy is None else norm_policy.version,
    )
    from agents.cognition.configuration import CognitionSocialConventionMode
    from agents.cognition.social_conventions import default_social_convention_policy

    convention_mode = CognitionSocialConventionMode(spec.social_convention_mode.value)
    convention_policy = None
    if convention_mode is CognitionSocialConventionMode.DETERMINISTIC:
        convention_policy = default_social_convention_policy()
    _LOG.debug(
        "cognition_config_social_convention_mode mode=%s policy_version=%s",
        convention_mode.value,
        None if convention_policy is None else convention_policy.version,
    )
    from agents.cognition.artifacts import ArtifactInterpretationMode
    from agents.cognition.collective_decisions import (
        default_collective_decision_policy,
    )
    from agents.cognition.configuration import (
        CognitionCollectiveDecisionMode,
        CognitionInstitutionalDecayMode,
        CognitionInstitutionalMemoryMode,
        CognitionInstitutionConceptMode,
        CognitionMediationMode,
        CognitionOfficeSuccessionMode,
        CognitionSemanticNamingMode,
        CognitionSymbolicLanguageMode,
        CognitionTranslationMode,
    )
    from agents.cognition.institution_concepts import (
        default_institution_concept_policy,
    )
    from agents.cognition.institutional_decay import (
        default_institutional_decay_policy,
    )
    from agents.cognition.institutional_memory import (
        default_institutional_memory_policy,
    )
    from agents.cognition.mediation import default_mediation_policy
    from agents.cognition.offices import default_office_concept_policy
    from agents.cognition.semantic_naming import default_semantic_naming_policy
    from agents.cognition.symbolic_language import (
        default_symbolic_language_policy,
    )
    from agents.cognition.translation import default_translation_policy

    artifact_mode = ArtifactInterpretationMode(spec.artifact_interpretation_mode.value)
    _LOG.debug(
        "cognition_config_artifact_interpretation_mode mode=%s",
        artifact_mode.value,
    )
    naming_mode = CognitionSemanticNamingMode(spec.semantic_naming_mode.value)
    naming_policy = None
    if naming_mode is CognitionSemanticNamingMode.DETERMINISTIC:
        naming_policy = default_semantic_naming_policy()
    _LOG.debug(
        "cognition_config_semantic_naming_mode mode=%s policy_version=%s",
        naming_mode.value,
        None if naming_policy is None else naming_policy.version,
    )
    symbolic_mode = CognitionSymbolicLanguageMode(spec.symbolic_language_mode.value)
    symbolic_policy = None
    if symbolic_mode is CognitionSymbolicLanguageMode.DETERMINISTIC:
        symbolic_policy = default_symbolic_language_policy()
    _LOG.debug(
        "cognition_config_symbolic_language_mode mode=%s policy_version=%s",
        symbolic_mode.value,
        None if symbolic_policy is None else symbolic_policy.version,
    )
    translation_mode = CognitionTranslationMode(spec.translation_mode.value)
    translation_policy = None
    if translation_mode is CognitionTranslationMode.DETERMINISTIC:
        translation_policy = default_translation_policy()
    _LOG.debug(
        "cognition_config_translation_mode mode=%s policy_version=%s",
        translation_mode.value,
        None if translation_policy is None else translation_policy.version,
    )
    institution_mode = CognitionInstitutionConceptMode(
        spec.institution_concept_mode.value
    )
    institution_policy = None
    if institution_mode is CognitionInstitutionConceptMode.DETERMINISTIC:
        institution_policy = default_institution_concept_policy()
    _LOG.debug(
        "cognition_config_institution_concept_mode mode=%s policy_version=%s",
        institution_mode.value,
        None if institution_policy is None else institution_policy.version,
    )
    office_mode = CognitionOfficeSuccessionMode(spec.office_succession_mode.value)
    office_policy = None
    if office_mode is CognitionOfficeSuccessionMode.DETERMINISTIC:
        office_policy = default_office_concept_policy()
    _LOG.debug(
        "cognition_config_office_succession_mode mode=%s policy_version=%s",
        office_mode.value,
        None if office_policy is None else office_policy.version,
    )
    collective_mode = CognitionCollectiveDecisionMode(
        spec.collective_decision_mode.value
    )
    collective_policy = None
    if collective_mode is CognitionCollectiveDecisionMode.DETERMINISTIC:
        collective_policy = default_collective_decision_policy()
    _LOG.debug(
        "cognition_config_collective_decision_mode mode=%s policy_version=%s",
        collective_mode.value,
        None if collective_policy is None else collective_policy.version,
    )
    mediation_mode = CognitionMediationMode(spec.mediation_mode.value)
    mediation_policy = None
    if mediation_mode is CognitionMediationMode.DETERMINISTIC:
        mediation_policy = default_mediation_policy()
    _LOG.debug(
        "cognition_config_mediation_mode mode=%s policy_version=%s",
        mediation_mode.value,
        None if mediation_policy is None else mediation_policy.version,
    )
    institutional_decay_mode = CognitionInstitutionalDecayMode(
        spec.institutional_decay_mode.value
    )
    institutional_decay_policy = None
    if institutional_decay_mode is CognitionInstitutionalDecayMode.DETERMINISTIC:
        institutional_decay_policy = default_institutional_decay_policy()
    from agents.cognition.configuration import (
        CognitionDiplomacyMode,
        CognitionDisputeMode,
        CognitionEvidenceMode,
        CognitionFormalRuleMode,
        CognitionMarketMode,
        CognitionOrganizationMode,
        CognitionOrganizedConflictMode,
        CognitionRepresentationMode,
        CognitionScientificHypothesesMode,
    )
    from agents.cognition.delegation_representation import (
        REPRESENTATION_POLICY_VERSION,
        default_representation_policy,
    )
    from agents.cognition.diplomacy import (
        DIPLOMACY_POLICY_VERSION,
        default_diplomacy_policy,
    )
    from agents.cognition.evidence_testimony import (
        EVIDENCE_TESTIMONY_POLICY_VERSION,
        default_evidence_policy,
    )
    from agents.cognition.formal_rules import (
        FORMAL_RULE_POLICY_VERSION,
        default_formal_rule_policy,
    )
    from agents.cognition.legal_disputes import (
        DISPUTE_POLICY_VERSION,
        default_dispute_policy,
    )
    from agents.cognition.organization_agency import (
        ORGANIZATION_AGENCY_POLICY_VERSION,
        default_organization_agency_policy,
    )
    from agents.cognition.organization_concepts import (
        default_organization_concept_policy,
    )
    from agents.cognition.organization_operations import (
        ORGANIZATION_OPERATION_POLICY_VERSION,
        default_organization_operation_policy,
    )
    from agents.cognition.organized_conflict import (
        ORGANIZED_CONFLICT_POLICY_VERSION,
        default_organized_conflict_policy,
    )

    organization_mode = (
        CognitionOrganizationMode.DETERMINISTIC
        if organizations_enabled
        else CognitionOrganizationMode.DISABLED
    )
    organization_policy = (
        default_organization_concept_policy() if organizations_enabled else None
    )
    organization_operation_policy = (
        default_organization_operation_policy() if organizations_enabled else None
    )
    organization_agency_policy = (
        default_organization_agency_policy() if organizations_enabled else None
    )
    from agents.cognition.market_institutions import (
        MARKET_INSTITUTIONS_POLICY_VERSION,
        default_market_institution_policy,
    )

    market_mode = (
        CognitionMarketMode.DETERMINISTIC
        if markets_enabled
        else CognitionMarketMode.DISABLED
    )
    market_policy = default_market_institution_policy() if markets_enabled else None
    _LOG.debug(
        "cognition_config_market_institution mode=%s policy_version=%s",
        market_mode.value,
        MARKET_INSTITUTIONS_POLICY_VERSION if market_policy is not None else None,
    )
    from agents.cognition.configuration import CognitionPriceMode
    from agents.cognition.emergent_prices import (
        EMERGENT_PRICES_POLICY_VERSION,
        default_emergent_price_policy,
    )

    price_enabled = markets_enabled and subjective_valuation_active
    price_mode = (
        CognitionPriceMode.DETERMINISTIC
        if price_enabled
        else CognitionPriceMode.DISABLED
    )
    price_policy = default_emergent_price_policy() if price_enabled else None
    _LOG.debug(
        "cognition_config_price_expectation mode=%s policy_version=%s",
        price_mode.value,
        EMERGENT_PRICES_POLICY_VERSION if price_policy is not None else None,
    )
    from agents.cognition.configuration import CognitionCreditMode
    from agents.cognition.credit_relationships import (
        CREDIT_RELATIONSHIPS_POLICY_VERSION,
        default_credit_relationship_policy,
    )

    credit_enabled = markets_enabled and structured_commitments_active
    credit_mode = (
        CognitionCreditMode.DETERMINISTIC
        if credit_enabled
        else CognitionCreditMode.DISABLED
    )
    credit_policy = default_credit_relationship_policy() if credit_enabled else None
    if credit_mode is CognitionCreditMode.DETERMINISTIC:
        _LOG.info(
            "credit_relationship_mode mode=%s policy_version=%s",
            credit_mode.value,
            CREDIT_RELATIONSHIPS_POLICY_VERSION,
        )
    else:
        _LOG.debug("credit_relationship_disabled")
    from agents.cognition.accounting_ledgers import (
        ACCOUNTING_LEDGERS_POLICY_VERSION,
        default_accounting_ledger_policy,
    )
    from agents.cognition.configuration import CognitionAccountingLedgerMode

    accounting_enabled = organizations_enabled and durable_records_active
    accounting_mode = (
        CognitionAccountingLedgerMode.DETERMINISTIC
        if accounting_enabled
        else CognitionAccountingLedgerMode.DISABLED
    )
    accounting_policy = (
        default_accounting_ledger_policy() if accounting_enabled else None
    )
    if accounting_mode is CognitionAccountingLedgerMode.DETERMINISTIC:
        _LOG.info(
            "accounting_ledger_mode mode=%s policy_version=%s",
            accounting_mode.value,
            ACCOUNTING_LEDGERS_POLICY_VERSION,
        )
    else:
        _LOG.debug("accounting_ledger_disabled")
    _LOG.debug(
        "cognition_config_organization_mode mode=%s",
        organization_mode.value,
    )
    _LOG.debug(
        "cognition_config_organization_operation mode=%s policy_version=%s",
        organization_mode.value,
        ORGANIZATION_OPERATION_POLICY_VERSION
        if organization_operation_policy is not None
        else None,
    )
    _LOG.debug(
        "cognition_config_organization_agency mode=%s policy_version=%s",
        organization_mode.value,
        ORGANIZATION_AGENCY_POLICY_VERSION
        if organization_agency_policy is not None
        else None,
    )
    representation_mode = (
        CognitionRepresentationMode.DETERMINISTIC
        if organizations_enabled
        else CognitionRepresentationMode.DISABLED
    )
    representation_policy = (
        default_representation_policy() if organizations_enabled else None
    )
    if representation_mode is CognitionRepresentationMode.DETERMINISTIC:
        _LOG.info(
            "cognition_representation_mode mode=%s policy_version=%s",
            representation_mode.value,
            REPRESENTATION_POLICY_VERSION,
        )
    else:
        _LOG.debug(
            "cognition_representation_mode mode=%s policy_version=%s",
            representation_mode.value,
            None,
        )
    diplomacy_mode = (
        CognitionDiplomacyMode.DETERMINISTIC
        if diplomacy_enabled
        else CognitionDiplomacyMode.DISABLED
    )
    diplomacy_policy = default_diplomacy_policy() if diplomacy_enabled else None
    if diplomacy_mode is CognitionDiplomacyMode.DETERMINISTIC:
        _LOG.info(
            "cognition_diplomacy_mode mode=%s policy_version=%s",
            diplomacy_mode.value,
            DIPLOMACY_POLICY_VERSION,
        )
    else:
        _LOG.debug(
            "cognition_diplomacy_mode mode=%s policy_version=%s",
            diplomacy_mode.value,
            None,
        )
    organized_conflict_mode = (
        CognitionOrganizedConflictMode.DETERMINISTIC
        if organized_conflict_enabled
        else CognitionOrganizedConflictMode.DISABLED
    )
    organized_conflict_policy = (
        default_organized_conflict_policy() if organized_conflict_enabled else None
    )
    if organized_conflict_mode is CognitionOrganizedConflictMode.DETERMINISTIC:
        _LOG.info(
            "cognition_organized_conflict_mode mode=%s policy_version=%s",
            organized_conflict_mode.value,
            ORGANIZED_CONFLICT_POLICY_VERSION,
        )
    else:
        _LOG.debug(
            "cognition_organized_conflict_mode mode=%s policy_version=%s",
            organized_conflict_mode.value,
            None,
        )
    formal_rule_mode = (
        CognitionFormalRuleMode.DETERMINISTIC
        if formal_rules_enabled
        else CognitionFormalRuleMode.DISABLED
    )
    formal_rule_policy = default_formal_rule_policy() if formal_rules_enabled else None
    if formal_rule_mode is CognitionFormalRuleMode.DETERMINISTIC:
        _LOG.info(
            "cognition_formal_rule_mode mode=%s policy_version=%s",
            formal_rule_mode.value,
            FORMAL_RULE_POLICY_VERSION,
        )
    else:
        _LOG.debug(
            "cognition_formal_rule_mode mode=%s policy_version=%s",
            formal_rule_mode.value,
            None,
        )
    scientific_hypotheses_mode = (
        CognitionScientificHypothesesMode.DETERMINISTIC
        if science_enabled
        else CognitionScientificHypothesesMode.DISABLED
    )
    if scientific_hypotheses_mode is CognitionScientificHypothesesMode.DETERMINISTIC:
        _LOG.info(
            "cognition_scientific_hypotheses_mode mode=%s policy_version=%s",
            scientific_hypotheses_mode.value,
            "scientific-hypotheses.v1",
        )
    else:
        _LOG.debug(
            "cognition_scientific_hypotheses_mode mode=%s policy_version=%s",
            scientific_hypotheses_mode.value,
            None,
        )
    dispute_mode = (
        CognitionDisputeMode.DETERMINISTIC
        if legal_disputes_enabled
        else CognitionDisputeMode.DISABLED
    )
    dispute_policy = default_dispute_policy() if legal_disputes_enabled else None
    _LOG.info(
        "cognition_dispute_mode mode=%s policy_version=%s",
        dispute_mode.value,
        DISPUTE_POLICY_VERSION if dispute_policy is not None else None,
    )
    evidence_mode = (
        CognitionEvidenceMode.DETERMINISTIC
        if legal_disputes_enabled
        else CognitionEvidenceMode.DISABLED
    )
    evidence_policy = default_evidence_policy() if legal_disputes_enabled else None
    _LOG.info(
        "cognition_evidence_mode mode=%s policy_version=%s",
        evidence_mode.value,
        EVIDENCE_TESTIMONY_POLICY_VERSION if evidence_policy is not None else None,
    )
    _LOG.debug(
        "cognition_evidence_mode_source flag=%s",
        legal_disputes_enabled,
    )
    _LOG.debug(
        "cognition_config_institutional_decay mode=%s policy_version=%s",
        institutional_decay_mode.value,
        None
        if institutional_decay_policy is None
        else institutional_decay_policy.version,
    )
    institutional_memory_mode = CognitionInstitutionalMemoryMode(
        spec.institutional_memory_mode.value
    )
    institutional_memory_policy = None
    if institutional_memory_mode is CognitionInstitutionalMemoryMode.DETERMINISTIC:
        institutional_memory_policy = default_institutional_memory_policy()
    _LOG.debug(
        "cognition_config_institutional_memory mode=%s policy_version=%s",
        institutional_memory_mode.value,
        None
        if institutional_memory_policy is None
        else institutional_memory_policy.version,
    )
    from agents.cognition.budget import policy_from_limits
    from agents.cognition.configuration import (
        CognitionBudgetMode,
        CognitionCulturalNarrativeMode,
    )
    from agents.cognition.cultural_narratives import (
        default_cultural_narrative_policy,
        default_generational_narrative_policy,
    )

    narrative_mode = CognitionCulturalNarrativeMode(spec.cultural_narrative_mode.value)
    narrative_policy = None
    if narrative_mode is CognitionCulturalNarrativeMode.DETERMINISTIC:
        narrative_policy = (
            default_generational_narrative_policy()
            if generational_narratives is not None
            else default_cultural_narrative_policy()
        )
    _LOG.debug(
        "cognition_config_cultural_narrative_mode mode=%s policy_version=%s",
        narrative_mode.value,
        None if narrative_policy is None else narrative_policy.version,
    )
    budget_mode = CognitionBudgetMode(spec.cognitive_budget_mode.value)
    budget_policy = None
    if budget_mode is CognitionBudgetMode.ENFORCED:
        limits = spec.cognitive_budget_limits
        if limits is None:
            raise ValueError(
                "cognitive_budget_limits required when mode is ENFORCED "
                "(code=limits_required)"
            )
        budget_policy = policy_from_limits(
            max_llm_calls_per_tick=limits.max_llm_calls_per_tick,
            max_tokens_per_tick=limits.max_tokens_per_tick,
            max_imagination_branches=limits.max_imagination_branches,
            max_planning_depth=limits.max_planning_depth,
            max_recalled_memories=limits.max_recalled_memories,
            max_tom_targets=limits.max_tom_targets,
            reflection_interval_ticks=limits.reflection_interval_ticks,
            timeout_seconds=limits.timeout_seconds,
            clock=None,
        )
    _LOG.debug(
        "cognition_config_cognitive_budget_mode mode=%s policy_version=%s",
        budget_mode.value,
        None if budget_policy is None else budget_policy.version,
    )
    return CognitionLoopConfig(
        memory_mode=CognitionMemoryMode(spec.memory_mode.value),
        imagination_mode=CognitionImaginationMode(spec.imagination_mode.value),
        mortality_appraisal_mode=(
            CognitionMortalityAppraisalMode.DISABLED
            if mortality_mode is MortalityMode.DISABLED
            else CognitionMortalityAppraisalMode.ENABLED
        ),
        emotional_state_mode=emotional_mode,
        identity_mode=identity_mode,
        world_model_mode=world_model_mode,
        world_model_policy=world_model_policy,
        theory_of_mind_mode=mind_mode,
        theory_of_mind_policy=mind_policy,
        consolidation_mode=CognitionConsolidationMode(spec.consolidation_mode.value),
        reflection_mode=reflection_mode,
        reflection_policy=reflection_policy,
        prospective_mode=prospective_mode,
        prospective_policy=prospective_policy,
        counterfactual_mode=counterfactual_mode,
        counterfactual_policy=counterfactual_policy,
        communication_strategy_mode=strategy_mode,
        communication_strategy_policy=strategy_policy,
        reputation_mode=reputation_mode,
        reputation_policy=reputation_policy,
        skill_learning_mode=skill_mode,
        competence_belief_policy=belief_policy,
        teaching_interaction_mode=teaching_mode,
        teaching_claim_policy=teaching_policy,
        territorial_claim_mode=territorial_mode,
        territorial_claim_policy=territorial_policy,
        borders_mode=borders_mode,
        borders_policy=borders_policy,
        migration_displacement_mode=migration_displacement_mode,
        migration_displacement_policy=migration_displacement_policy,
        group_formation_mode=group_mode,
        group_formation_policy=group_policy,
        social_norm_mode=norm_mode,
        social_norm_policy=norm_policy,
        social_convention_mode=convention_mode,
        social_convention_policy=convention_policy,
        artifact_interpretation_mode=artifact_mode,
        semantic_naming_mode=naming_mode,
        semantic_naming_policy=naming_policy,
        symbolic_language_mode=symbolic_mode,
        symbolic_language_policy=symbolic_policy,
        translation_mode=translation_mode,
        translation_policy=translation_policy,
        institution_concept_mode=institution_mode,
        institution_concept_policy=institution_policy,
        office_succession_mode=office_mode,
        office_concept_policy=office_policy,
        collective_decision_mode=collective_mode,
        collective_decision_policy=collective_policy,
        mediation_mode=mediation_mode,
        mediation_policy=mediation_policy,
        institutional_memory_mode=institutional_memory_mode,
        institutional_memory_policy=institutional_memory_policy,
        institutional_decay_mode=institutional_decay_mode,
        institutional_decay_policy=institutional_decay_policy,
        organization_concept_mode=organization_mode,
        organization_concept_policy=organization_policy,
        organization_operation_policy=organization_operation_policy,
        organization_agency_policy=organization_agency_policy,
        market_institution_mode=market_mode,
        market_institution_policy=market_policy,
        price_expectation_mode=price_mode,
        price_expectation_policy=price_policy,
        credit_relationship_mode=credit_mode,
        credit_relationship_policy=credit_policy,
        accounting_ledger_mode=accounting_mode,
        accounting_ledger_policy=accounting_policy,
        formal_rule_mode=formal_rule_mode,
        formal_rule_policy=formal_rule_policy,
        scientific_hypotheses_mode=scientific_hypotheses_mode,
        dispute_mode=dispute_mode,
        dispute_policy=dispute_policy,
        evidence_mode=evidence_mode,
        evidence_policy=evidence_policy,
        representation_mode=representation_mode,
        representation_policy=representation_policy,
        diplomacy_mode=diplomacy_mode,
        diplomacy_policy=diplomacy_policy,
        organized_conflict_mode=organized_conflict_mode,
        organized_conflict_policy=organized_conflict_policy,
        cultural_narrative_mode=narrative_mode,
        cultural_narrative_policy=narrative_policy,
        generational_narrative_spec_digest=_generational_narrative_spec_digest(
            generational_narratives
        ),
        cognitive_budget_mode=budget_mode,
        cognitive_budget_policy=budget_policy,
        production_knowledge_mode=CognitionProductionKnowledgeMode(
            spec.production_knowledge_mode.value
        ),
        supply_chains_active=supply_chains_active,
        drive_overrides=tuple(
            CognitionDriveOverride(
                kind=item.kind,
                baseline=item.baseline,
                sensitivity=item.sensitivity,
            )
            for item in spec.drive_overrides
        ),
    )


def _model_router_for(config: SimulationRunnerConfig) -> ModelRouter | None:
    """Build the immutable resolver shared by transport and recorder."""
    if config.model_routing is None:
        return None
    base_model = config.provider.model
    if base_model is None:
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.INVALID_CONFIG,
            stage="model_routing_base_model",
        )
    return ModelRouter(base_model=base_model, spec=config.model_routing)


def _replay_guard_for(config: SimulationRunnerConfig) -> ReplayIntegrityGuard | None:
    """Open the pre-commit integrity guard only for required routed replay."""
    if config.model_routing is None:
        return None
    if config.provider.recording_policy is not RecordingPolicy.REPLAY:
        return None
    if config.provider.exact_reproducibility is not ExactReproducibilityMode.REQUIRED:
        return None
    return ReplayIntegrityGuard()


def _routed_tasks_for(
    config: SimulationRunnerConfig,
) -> frozenset[CognitiveModelTask]:
    if config.model_routing is None:
        return frozenset()
    return frozenset(task for task, _ in config.model_routing.models)


def _default_provider(
    settings: RunnerProviderSettings,
    credentials: ProviderCredentials,
    *,
    sleep: AsyncSleep | None,
    monotonic: MonotonicClock | None,
    recording_store: RecordingStoreSettings | None = None,
    on_replay_consumed: object | None = None,
    model_router: ModelRouter | None = None,
    integrity_guard: object | None = None,
    llm_audit_sink: object | None = None,
) -> AsyncCloseable:
    if settings.recording_policy is RecordingPolicy.DETERMINISTIC_FAKE:
        _LOG.info(
            "provider_deterministic_fake adapter_kind=%s recording_policy=%s "
            "store_configured=%s routed=%s",
            settings.adapter_kind.value,
            settings.recording_policy.value,
            False,
            model_router is not None,
        )
        return DeterministicFakeLLMProvider(model_router=model_router)

    if settings.recording_policy in _RECORDING_STORE_POLICIES:
        if recording_store is None:
            _LOG.error(
                "provider_construction_failed reason=recording_store_required "
                "recording_policy=%s",
                settings.recording_policy.value,
            )
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.PROVIDER_FAILED,
                stage="recording_store_required",
            )
        if monotonic is None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.PROVIDER_FAILED,
                stage="provider_clocks",
            )
        inner = _inner_provider_for_recording(
            settings,
            credentials,
            sleep=sleep,
            monotonic=monotonic,
            model_router=model_router,
        )
        store = create_filesystem_recording_store(recording_store.root_dir)
        mode = RecordingMode(settings.recording_policy.value)
        _LOG.info(
            "provider_recording_wrap mode=%s adapter_kind=%s store_configured=%s "
            "lookup_mode=%s",
            mode.value,
            settings.adapter_kind.value,
            True,
            recording_store.lookup_mode.value,
        )
        _LOG.debug(
            "recording_store_configured namespace_prefix=%s lookup_mode=%s",
            hashlib.sha256(recording_store.cache_namespace.encode("utf-8")).hexdigest()[
                :12
            ],
            recording_store.lookup_mode.value,
        )
        return wrap_recording_provider(
            inner=inner,
            mode=mode,
            store=store,
            cache_namespace=recording_store.cache_namespace,
            lookup_mode=recording_store.lookup_mode,
            structured_output_mode=settings.structured_output_mode,
            provider_name=(
                "openai_compatible"
                if settings.adapter_kind is ProviderAdapterKind.OPENAI_COMPATIBLE
                else settings.adapter_kind.value
            ),
            model_name=settings.model or "unspecified",
            monotonic=monotonic,
            defaults=ProviderDefaults(temperature=settings.temperature),
            model_router=model_router,
            require_exact_replay=(
                settings.exact_reproducibility is ExactReproducibilityMode.REQUIRED
            ),
            integrity_guard=integrity_guard,
            on_replay_consumed=on_replay_consumed,  # type: ignore[arg-type]
            adapter_name=settings.adapter_kind.value,
            llm_audit_sink=llm_audit_sink,
        )

    if settings.adapter_kind is ProviderAdapterKind.DISABLED:
        return DisabledLLMProvider()
    if sleep is None or monotonic is None:
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.PROVIDER_FAILED,
            stage="provider_clocks",
        )
    factory_config = ProviderFactoryConfig(
        adapter_kind=settings.adapter_kind,
        model=settings.model,
        base_url=credentials.base_url,
        api_key=credentials.api_key,
        mode=settings.structured_output_mode,
        temperature=settings.temperature,
        max_attempts=settings.retry_count,
        per_attempt_timeout_seconds=settings.per_attempt_timeout_seconds,
        total_deadline_seconds=settings.total_deadline_seconds,
        max_request_bytes=settings.max_request_bytes,
        max_response_bytes=settings.max_response_bytes,
        max_header_bytes=settings.max_header_bytes,
        send_correlation_header=settings.send_correlation_header,
    )
    _LOG.info(
        "provider_live adapter_kind=%s recording_policy=%s store_configured=%s",
        settings.adapter_kind.value,
        settings.recording_policy.value,
        False,
    )
    return create_llm_provider(
        factory_config,
        sleep=sleep,
        monotonic=monotonic,
        model_router=model_router,
    )


def _inner_provider_for_recording(
    settings: RunnerProviderSettings,
    credentials: ProviderCredentials,
    *,
    sleep: AsyncSleep | None,
    monotonic: MonotonicClock,
    model_router: ModelRouter | None = None,
) -> AsyncCloseable:
    """Build the inner provider for record/cache/replay wraps."""
    if settings.recording_policy is RecordingPolicy.REPLAY:
        # Non-network stub; generate must never be reached on a store hit.
        return DeterministicFakeLLMProvider(provider_name="replay_stub")
    if settings.adapter_kind is ProviderAdapterKind.DISABLED:
        return DisabledLLMProvider()
    if settings.adapter_kind is ProviderAdapterKind.OPENAI_COMPATIBLE:
        if sleep is None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.PROVIDER_FAILED,
                stage="provider_clocks",
            )
        return create_llm_provider(
            ProviderFactoryConfig(
                adapter_kind=settings.adapter_kind,
                model=settings.model,
                base_url=credentials.base_url,
                api_key=credentials.api_key,
                mode=settings.structured_output_mode,
                temperature=settings.temperature,
                max_attempts=settings.retry_count,
                per_attempt_timeout_seconds=settings.per_attempt_timeout_seconds,
                total_deadline_seconds=settings.total_deadline_seconds,
                max_request_bytes=settings.max_request_bytes,
                max_response_bytes=settings.max_response_bytes,
                max_header_bytes=settings.max_header_bytes,
                send_correlation_header=settings.send_correlation_header,
            ),
            sleep=sleep,
            monotonic=monotonic,
            model_router=model_router,
        )
    return DeterministicFakeLLMProvider(model_router=model_router)


def _consolidation_selector_for(
    settings: RunnerProviderSettings,
    provider: AsyncCloseable,
    mode: CognitionConsolidationMode,
) -> object | None:
    """Bind a consolidation selector only for LLM-assisted sleep."""
    if mode is not CognitionConsolidationMode.LLM_ASSISTED:
        return None
    from agents.cognition.consolidation import LLMOfflineConsolidationSelector

    if _llm_assisted_provider_bound(settings):
        return LLMOfflineConsolidationSelector(provider)  # type: ignore[arg-type]
    return LLMOfflineConsolidationSelector(None)


def _reflection_selector_for(
    settings: RunnerProviderSettings,
    provider: AsyncCloseable,
    mode: CognitionReflectionMode,
) -> object | None:
    """Bind a reflection selector only for LLM-assisted reflection."""
    if mode is not CognitionReflectionMode.LLM_ASSISTED:
        return None
    from agents.cognition.reflection import LLMReflectionSelector

    if _llm_assisted_provider_bound(settings):
        return LLMReflectionSelector(provider)  # type: ignore[arg-type]
    return LLMReflectionSelector(None)


def _llm_assisted_provider_bound(settings: RunnerProviderSettings) -> bool:
    """Whether LLM-assisted cognition may use the constructed provider."""
    if settings.recording_policy not in _LLM_ASSISTED_POLICIES:
        return False
    if settings.recording_policy is RecordingPolicy.LIVE:
        return settings.adapter_kind is ProviderAdapterKind.OPENAI_COMPATIBLE
    return True


def _reconstructor_for(
    settings: RunnerProviderSettings,
    provider: AsyncCloseable,
) -> MemoryReconstructor:
    if settings.recording_policy is RecordingPolicy.DETERMINISTIC_FAKE:
        return DeterministicMemoryReconstructor()
    if (
        settings.adapter_kind is ProviderAdapterKind.DISABLED
        and settings.recording_policy is RecordingPolicy.LIVE
    ):
        return DeterministicMemoryReconstructor()
    if settings.recording_policy in _LLM_ASSISTED_POLICIES:
        return LLMMemoryReconstructor(provider)  # type: ignore[arg-type]
    return DeterministicMemoryReconstructor()


_ROUTINE_AUDITED_BASE_VERSIONS: Final[frozenset[str]] = frozenset(
    {
        RUNNER_SCHEMA_VERSION_V4,
        RUNNER_SCHEMA_VERSION_V5,
        RUNNER_SCHEMA_VERSION_V6,
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V22,
    }
)
_ROUTINE_NORMALIZED_COGNITION_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "agent_id",
        "memory_mode",
        "imagination_mode",
        "drive_overrides",
        "consolidation_mode",
        "reflection_mode",
        "prospective_mode",
        "production_knowledge_mode",
        "production_catalog",
        "cognitive_budget_mode",
        "cognitive_budget_limits",
    }
)


def routine_policy_eligible(config: SimulationRunnerConfig) -> bool:
    """Whether this audited config may execute routine shortcuts.

    Unreviewed non-default per-agent strategies keep the rich path so their
    stage work is never silently skipped. The envelope stays valid on other
    bases; only the shortcut is withheld.
    """
    if type(config) is not SimulationRunnerConfig:
        raise TypeError("config must be SimulationRunnerConfig")
    if config.routine_policy is None:
        return False
    if config.schema_version not in _ROUTINE_AUDITED_BASE_VERSIONS:
        return False
    if (
        config.capability_flags.any_enabled()
        or config.v3_capability_flags.any_enabled()
        or config.v4_capability_flags.any_enabled()
    ):
        return False
    for agent in config.agents:
        baseline = AgentCognitionSpec(agent_id=agent.agent_id)
        for field_info in fields(AgentCognitionSpec):
            if field_info.name in _ROUTINE_NORMALIZED_COGNITION_FIELDS:
                continue
            if getattr(agent.cognition, field_info.name) != getattr(
                baseline, field_info.name
            ):
                return False
    return True


def _counterpart_resolver(
    translator: RegistrationTranslator,
) -> Callable[[EntityId], AgentId | None]:
    def resolve(entity_id: EntityId) -> AgentId | None:
        try:
            return translator.to_agent_id(entity_id)
        except KeyError:
            return None

    return resolve


def _unwrap_arbiter_decision(decision: object | None) -> AgentCommand | None:
    """Normalize typed arbiter decisions and legacy raw commands."""
    if decision is None:
        return None
    command = getattr(decision, "command", None)
    if command is not None and getattr(decision, "milestone_id", None) is not None:
        return require_agent_command(command)
    return require_agent_command(decision)


@dataclass(frozen=True, slots=True)
class _AgentBundle:
    """Owner-scoped services for one registered agent."""

    runtime: AgentRuntime
    bundle: SubjectiveOwnerBundle
    memory_service: MemoryService
    belief_service: SemanticBeliefService
    relationship_service: RelationshipService
    subjective_state: SubjectiveStateService
    memory_retriever: ReferenceMemoryRetriever | ScopedMemoryRetriever | None = None


@dataclass(frozen=True, slots=True)
class _DetachedBoundaryInputs:
    """Detached owner/runtime/world inputs for a finalized boundary.

    Assembled identically for fork capture (nonterminal only) and terminal-safe
    research inspection. This type never feeds cognition or world state.
    """

    boundary_tick: Tick
    boundary_revision: WorldRevision
    config_fingerprint: str
    registrations: tuple[AgentRegistration, ...]
    runtime_states: tuple[AgentRuntimeForkState, ...]
    owner_states: tuple[SubjectiveOwnerForkState, ...]
    snapshot: WorldSnapshot

    def owner_state(self, agent_id: AgentId) -> SubjectiveOwnerForkState:
        for state in self.owner_states:
            if state.scope.owner_id == agent_id:
                return state
        raise ForkCheckpointError("fork_roster_mismatch", "owner state is not captured")


def _validate_event_driven_checkpoint(
    config: SimulationRunnerConfig,
    engine: WorldEngine,
    checkpoint: RunnerRuntimeCheckpoint,
) -> EventDrivenCognitionCheckpoint | None:
    from world.lifecycle import AgentLifecycleRecord

    mismatch = "event_driven_checkpoint_mismatch"
    spec = config.event_driven_cognition
    sidecar = checkpoint.event_driven_cognition_state
    if spec is None and sidecar is None:
        return None
    if spec is None or type(sidecar) is not EventDrivenCognitionCheckpoint:
        raise ValueError(mismatch)
    expected_schedule_sha256 = (
        None
        if config.hierarchical_scheduler is None
        else scheduler_schedule_fingerprint(config)
    )
    if sidecar.schedule_sha256 != expected_schedule_sha256:
        raise ValueError(mismatch)
    boundary = sidecar.boundary_tick
    roster = {item.agent_id for item in engine.ordered_registrations}
    states = {state.agent_id: state for state in checkpoint.runtime_states}
    if (
        type(boundary) is not int
        or type(sidecar.spec) is not type(spec)
        or sidecar.spec != spec
        or boundary != checkpoint.ticks_committed
        or boundary != checkpoint.engine_tick
        or boundary != engine.tick.value
        or checkpoint.engine_revision != engine.revision.value
        or checkpoint.pending_count != 0
        or checkpoint.pending_tick is not None
        or len(states) != len(checkpoint.runtime_states)
        or states.keys() != roster
        or type(sidecar.rows) is not tuple
        or type(sidecar.newly_bound) is not tuple
    ):
        raise ValueError(mismatch)
    if boundary == 0:
        if sidecar.rows or sidecar.newly_bound:
            raise ValueError(mismatch)
        return sidecar
    cursors: dict[AgentId, OwnerWakeState] = {}
    for row in sidecar.rows:
        if type(row) is not tuple or len(row) != 2:
            raise ValueError(mismatch)
        owner, state = row
        if type(owner) is not AgentId or type(state) is not OwnerWakeState:
            raise ValueError(mismatch)
        probe = state.last_scheduled_reflection_probe_tick
        runtime = states.get(owner)
        if (
            owner in cursors
            or not state.has_valid_signature()
            or type(state.last_screened_tick) is not int
            or type(state.last_invocation_tick) is not int
            or state.last_screened_tick != boundary - 1
            or not 0 <= state.last_invocation_tick <= state.last_screened_tick
            or (
                probe is not None
                and (
                    type(probe) is not int
                    or not 0 <= probe <= state.last_invocation_tick
                )
            )
            or runtime is None
            or runtime.last_observation_key is None
            or runtime.last_observation_key[0] != state.last_invocation_tick
        ):
            raise ValueError(mismatch)
        cursors[owner] = state
    if any(type(owner) is not AgentId for owner in sidecar.newly_bound):
        raise ValueError(mismatch)
    newly_bound = set(sidecar.newly_bound)
    if tuple(cursors) != tuple(
        sorted(cursors, key=lambda item: item.value)
    ) or sidecar.newly_bound != tuple(sorted(newly_bound, key=lambda item: item.value)):
        raise ValueError(mismatch)
    terminal = {
        owner
        for owner, state in states.items()
        if state.status is AgentRuntimeStatus.TERMINAL
    }
    if set(cursors).intersection(newly_bound | terminal) or newly_bound & terminal:
        raise ValueError(mismatch)
    if set(cursors) | newly_bound | terminal != roster:
        raise ValueError(mismatch)
    if newly_bound:
        founders = {item.agent_id for item in config.ordered_registrations()}
        entry_ids = {
            row.agent_id
            for row in engine.lifecycle_records
            if type(row) is AgentLifecycleRecord and row.entry_tick == boundary - 1
        }
        for owner in newly_bound:
            runtime = states[owner]
            if (
                owner in founders
                or owner.value not in entry_ids
                or runtime.last_observation_key is not None
                or runtime.processed_invocation_count != 0
                or runtime.internal_state.invocation_count != 0
            ):
                raise ValueError(mismatch)
    return sidecar


@dataclass(slots=True)
class _EventDrivenAttempt:
    tick: int
    revision: int
    wake_states: dict[AgentId, OwnerWakeState]
    pendings: list[PendingRuntimeFinalization]
    commands: list[FinalizationCommand]
    lod_rows: list[CognitiveLodOwnerRow]
    scheduler_decision: SchedulerTickDecision | None = None
    wake_counts: Counter[WakeReason] = field(default_factory=Counter)
    terminal_owners: list[AgentId] = field(default_factory=list)
    idle_count: int = 0
    commit_entered: bool = False
    durable_commit_task: asyncio.Task[TickResult] | None = None
    running: bool = True
    blocked: bool = False
    population_synced: bool = False
    newly_bound: tuple[AgentId, ...] = ()
    owner_index: int = 0
    owners_aborted: int = 0
    owner_finalized: bool = False
    collector_acknowledged: bool = False
    boundary_complete: bool = False
    routine_states: dict[AgentId, RoutineOwnerState] = field(default_factory=dict)
    routine_screened: dict[AgentId, RoutineContext] = field(default_factory=dict)
    routine_health: dict[AgentId, tuple[float, bool]] = field(default_factory=dict)
    routine_attempts: dict[AgentId, tuple[int, RoutineAttempt]] = field(
        default_factory=dict
    )
    routine_flags: dict[AgentId, bool] = field(default_factory=dict)
    routine_vetoes: dict[AgentId, bool] = field(default_factory=dict)
    routine_reasons: Counter[str] = field(default_factory=Counter)
    routine_shortcuts: int = 0
    routine_eligible: int = 0
    routine_completion: bool = False

    def recovery_required(self) -> RunnerAttemptReceipt:
        return RunnerAttemptReceipt(
            tick=self.tick,
            status=RunnerAttemptStatus.ABORTED,
            submission_count=len(self.commands),
            finalized_count=self.owner_index,
            stop_reason=RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED,
        )


class SimulationRunner:
    """Owns configured world engine, agent runtimes, and provider lifecycle."""

    __slots__ = (
        "_active_ordinals",
        "_agents",
        "_attempt_receipts",
        "_bootstrap",
        "_bootstrap_checkpoint",
        "_boundary_observer",
        "_civilization_capture",
        "_closed",
        "_cognition_counters",
        "_cognitive_lod_capture_fault_code",
        "_cognitive_lod_capture_fault_tick",
        "_cognitive_lod_resolver",
        "_cognitive_lod_sink",
        "_commons_governance_boundary_sink",
        "_commons_governance_capture_failed",
        "_commons_governance_capture_failure_boundary",
        "_commons_governance_capture_failure_code",
        "_commons_governance_capture_last_boundary",
        "_config",
        "_crash_hook",
        "_criteria",
        "_criterion_decisions",
        "_criterion_status",
        "_cultural_boundary_sink",
        "_cultural_capture_failed",
        "_cultural_capture_failure_boundary",
        "_cultural_capture_failure_code",
        "_cultural_capture_last_boundary",
        "_cultural_missing_prefix_through",
        "_diagnostics",
        "_durable",
        "_engine",
        "_event_driven_attempt",
        "_event_driven_newly_bound",
        "_event_driven_wake_states",
        "_factories",
        "_finalized_tick_ids",
        "_finalized_tick_receipts",
        "_finished_result",
        "_generational_boundary_stage",
        "_generational_progress",
        "_goal_transition_receipts",
        "_injected_stop",
        "_intervention_arbiter",
        "_lineage_boundary_sink",
        "_lineage_capture_failed",
        "_lineage_capture_failure_boundary",
        "_lineage_capture_failure_code",
        "_lineage_capture_last_boundary",
        "_observation_sink",
        "_pending_finalizations",
        "_population_accumulator",
        "_provider",
        "_published_boundaries",
        "_replay_integrity_guard",
        "_retired_owner_count",
        "_retirement_unsupported_count",
        "_routine_enabled",
        "_routine_states",
        "_run_config",
        "_run_id",
        "_runtimes",
        "_scheduler_schedule_sha256",
        "_started",
        "_stop_evidence",
        "_terminal_receipt",
        "_ticks_committed",
    )

    def __init__(
        self,
        *,
        config: SimulationRunnerConfig,
        run_id: RunId,
        run_config: SimulationRunConfig,
        bootstrap: WorldBootstrap,
        engine: WorldEngine,
        runtimes: Sequence[AgentRuntime],
        agents: Sequence[_AgentBundle],
        provider: AsyncCloseable,
        diagnostics: object,
        durable: PersistentSimulationService | None = None,
        pending_finalizations: PendingFinalizationRepository | None = None,
        observation_sink: ExperimentalObservationSink | None = None,
        crash_hook: Callable[[RunnerCrashPoint, int | None], None] | None = None,
        factories: RunnerDependencyFactories | None = None,
        criteria: Sequence[object] = (),
        boundary_observer: object | None = None,
        bootstrap_snapshot: WorldSnapshot | None = None,
        replay_integrity_guard: object | None = None,
    ) -> None:
        self._config = config
        self._cognitive_lod_resolver = (
            None if config.cognitive_lod is None else config.cognitive_lod.resolver()
        )
        self._cognitive_lod_sink: CognitiveLodSink | None = None
        self._cognitive_lod_capture_fault_code: str | None = None
        self._cognitive_lod_capture_fault_tick: int | None = None
        self._run_id = run_id
        self._run_config = run_config
        self._bootstrap = bootstrap
        self._bootstrap_checkpoint = (
            bootstrap_snapshot
            if bootstrap_snapshot is not None
            else _bootstrap_snapshot(engine)
        )
        self._engine = engine
        self._event_driven_attempt: _EventDrivenAttempt | None = None
        self._event_driven_wake_states: dict[AgentId, OwnerWakeState] = {}
        self._event_driven_newly_bound: tuple[AgentId, ...] = ()
        self._routine_enabled = routine_policy_eligible(config)
        self._routine_states: dict[AgentId, RoutineOwnerState] = {}
        self._scheduler_schedule_sha256 = (
            None
            if config.hierarchical_scheduler is None
            else scheduler_schedule_fingerprint(config)
        )
        self._runtimes = tuple(runtimes)
        self._agents = tuple(agents)
        self._active_ordinals = self._build_active_ordinals()
        self._retired_owner_count = 0
        self._retirement_unsupported_count = 0
        self._provider = provider
        self._replay_integrity_guard = replay_integrity_guard
        self._diagnostics = diagnostics
        self._durable = durable
        self._pending_finalizations = pending_finalizations
        self._observation_sink = (
            observation_sink
            if observation_sink is not None
            else ExperimentalObservationSink()
        )
        self._crash_hook = crash_hook
        self._factories = (
            factories if factories is not None else RunnerDependencyFactories()
        )
        self._closed = False
        self._started = False
        self._ticks_committed = 0
        self._injected_stop = False
        self._intervention_arbiter: object | None = None
        self._finalized_tick_receipts: list[FinalizedTickReceipt] = []
        self._goal_transition_receipts: list[GoalTransitionReceipt] = []
        self._cognition_counters = CognitionCounters()
        self._generational_progress: PopulationProgress | None = None
        self._population_accumulator: PopulationProgressAccumulator | None = None
        self._stop_evidence: StopEvidence | None = None
        self._terminal_receipt: RunnerAttemptReceipt | None = None
        self._criteria = tuple(criteria)
        self._criterion_status = ExperimentCriterionEvaluationStatus.NOT_CONFIGURED
        self._criterion_decisions: dict[tuple[int, str, str], object] = {}
        self._generational_boundary_stage = GenerationalBoundaryStage.IDLE
        self._boundary_observer = boundary_observer
        self._civilization_capture: CivilizationCaptureCoordinator | None = None
        self._cultural_boundary_sink: CulturalBoundarySink | None = None
        self._cultural_capture_failed = False
        self._cultural_capture_failure_boundary: int | None = None
        self._cultural_capture_failure_code: str | None = None
        self._cultural_capture_last_boundary: int | None = None
        self._cultural_missing_prefix_through: int | None = None
        self._commons_governance_boundary_sink: CommonsGovernanceBoundarySink | None = (
            None
        )
        self._commons_governance_capture_failed = False
        self._commons_governance_capture_failure_boundary: int | None = None
        self._commons_governance_capture_failure_code: str | None = None
        self._commons_governance_capture_last_boundary: int | None = None
        self._lineage_boundary_sink: object | None = None
        self._lineage_capture_failed = False
        self._lineage_capture_failure_boundary: int | None = None
        self._lineage_capture_failure_code: str | None = None
        self._lineage_capture_last_boundary: int | None = None
        self._published_boundaries: set[int] = set()
        self._attempt_receipts: list[RunnerAttemptReceipt] = []
        self._finished_result: SimulationRunnerResult | None = None
        self._finalized_tick_ids: set[int] = set()

    @property
    def config(self) -> SimulationRunnerConfig:
        return self._config

    @property
    def config_fingerprint(self) -> str:
        return runner_config_fingerprint(self._config)

    @property
    def run_id(self) -> RunId:
        return self._run_id

    @property
    def ticks_committed(self) -> int:
        return self._ticks_committed

    @property
    def finalized_tick_receipts(self) -> tuple[FinalizedTickReceipt, ...]:
        """Detached finalized receipts in commit order."""
        return tuple(self._finalized_tick_receipts)

    @property
    def run_config(self) -> SimulationRunConfig:
        return self._run_config

    @property
    def bootstrap(self) -> WorldBootstrap:
        return self._bootstrap

    @property
    def engine(self) -> WorldEngine:
        return self._engine

    @property
    def runtimes(self) -> tuple[AgentRuntime, ...]:
        return self._runtimes

    @property
    def active_ordinals(self) -> tuple[int, ...]:
        """Permanent registration ordinals eligible for cognition."""
        return tuple(self._active_ordinals)

    @property
    def active_runtime_count(self) -> int:
        return len(self._active_ordinals)

    @property
    def retired_owner_count(self) -> int:
        return self._retired_owner_count

    @property
    def retirement_unsupported_count(self) -> int:
        return self._retirement_unsupported_count

    def _build_active_ordinals(self) -> list[int]:
        active = [
            ordinal
            for ordinal, runtime in enumerate(self._runtimes)
            if runtime.status is not AgentRuntimeStatus.TERMINAL
        ]
        if len(active) != len(set(active)):
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="duplicate_active_ordinal",
            )
        return active

    def _rebuild_active_ordinals(self) -> None:
        self._active_ordinals = self._build_active_ordinals()

    async def _retire_terminal_active_ordinals(self) -> None:
        """Drop terminal owners and optionally freeze their live graphs.

        The complete registration roster and every historical export remain in
        ``_runtimes``/``_agents``. Ordinals are never compacted or reused.
        Retirement prepares a cohort first (across awaited exports) and then
        swaps every successful pair in ordinal order without an intervening
        await, so a large death cohort builds one replacement roster.
        """
        before = len(self._active_ordinals)
        terminal = [
            ordinal
            for ordinal in tuple(self._active_ordinals)
            if self._runtimes[ordinal].status is AgentRuntimeStatus.TERMINAL
        ]
        if terminal and self._factories.retention_policy.retire_dead_owners:
            prepared: list[tuple[int, RetiredOwnerRecord, RetiredOwnerBundle]] = []
            for ordinal in terminal:
                prepared_owner = await self._prepare_retired_owner(ordinal)
                if prepared_owner is not None:
                    prepared.append(prepared_owner)
            if prepared:
                agents = list(self._agents)
                for ordinal, record, retired_bundle in prepared:
                    self._apply_retired_owner(ordinal, record, retired_bundle, agents)
                self._agents = tuple(agents)
        self._active_ordinals = [
            ordinal
            for ordinal in self._active_ordinals
            if self._runtimes[ordinal].status is not AgentRuntimeStatus.TERMINAL
        ]
        retired = before - len(self._active_ordinals)
        if retired:
            _LOG.debug(
                "runner_active_ordinals_retired run_id=%s retired=%s active=%s "
                "frozen=%s unsupported=%s roster=%s",
                self._run_id.value,
                retired,
                len(self._active_ordinals),
                self._retired_owner_count,
                self._retirement_unsupported_count,
                len(self._runtimes),
            )

    async def _prepare_retired_owner(
        self, ordinal: int
    ) -> tuple[int, RetiredOwnerRecord, RetiredOwnerBundle] | None:
        """Export one terminal owner without mutating live runner state."""
        runtime = self._runtimes[ordinal]
        if runtime.retired_record is not None:
            return None
        bundle = self._agents[ordinal]
        if not isinstance(bundle.bundle, ForkCapableSubjectiveOwnerBundle):
            self._retirement_unsupported_count += 1
            _LOG.warning(
                "runner_retirement_unsupported run_id=%s agent_id=%s "
                "reason_code=owner_bundle_not_fork_capable",
                self._run_id.value,
                runtime.agent_id.value,
            )
            return None
        # TERMINAL is entered only from a dead-self observation in this runtime;
        # it is not an error-terminal status.
        try:
            runtime_state = runtime.export_fork_state()
            subjective_state = await bundle.bundle.export_fork_state()
            record = RetiredOwnerRecord(
                run_id=self._run_id,
                agent_id=runtime.agent_id,
                entity_id=self._engine.ordered_registrations[ordinal].entity_id,
                ordinal=ordinal,
                boundary_tick=Tick(self._ticks_committed),
                death_tick=Tick(
                    max(
                        0,
                        self._ticks_committed - 1
                        if runtime.terminal_tick is None
                        else runtime.terminal_tick,
                    )
                ),
                runtime_checkpoint=runtime.export_runtime_checkpoint(),  # type: ignore[arg-type]
                runtime_fork_state=runtime_state,
                subjective_state=subjective_state,
                audits=runtime_state.audits,
                cultural_channels=runtime.retirement_cultural_channels(),
                civilization_enabled=runtime.retirement_civilization_flags(),
            )
            return ordinal, record, RetiredOwnerBundle(record)
        except Exception as exc:
            _LOG.warning(
                "runner_retirement_failed run_id=%s agent_id=%s reason_code=%s",
                self._run_id.value,
                runtime.agent_id.value,
                type(exc).__name__,
            )
            self._retirement_unsupported_count += 1
            return None

    def _apply_retired_owner(
        self,
        ordinal: int,
        record: RetiredOwnerRecord,
        retired_bundle: RetiredOwnerBundle,
        agents: list[_AgentBundle],
    ) -> None:
        """Swap one prepared runtime/roster pair with no intervening await."""
        runtime = self._runtimes[ordinal]
        try:
            runtime.freeze_terminal(record)
            agents[ordinal] = _AgentBundle(
                runtime=runtime,
                bundle=retired_bundle,
                memory_service=retired_bundle.memory,
                belief_service=retired_bundle.belief,
                relationship_service=retired_bundle.relationship,
                subjective_state=retired_bundle.commit_service,
                memory_retriever=None,
            )
            self._retired_owner_count += 1
            _LOG.info(
                "runner_owner_retired run_id=%s agent_id=%s ordinal=%s "
                "boundary_tick=%s",
                self._run_id.value,
                runtime.agent_id.value,
                ordinal,
                self._ticks_committed,
            )
        except Exception as exc:
            _LOG.warning(
                "runner_retirement_failed run_id=%s agent_id=%s reason_code=%s",
                self._run_id.value,
                runtime.agent_id.value,
                type(exc).__name__,
            )
            self._retirement_unsupported_count += 1

    async def _freeze_retired_owner(self, ordinal: int) -> None:
        prepared = await self._prepare_retired_owner(ordinal)
        if prepared is None:
            return
        _, record, retired_bundle = prepared
        agents = list(self._agents)
        self._apply_retired_owner(ordinal, record, retired_bundle, agents)
        self._agents = tuple(agents)

    @classmethod
    async def from_config(
        cls,
        config: SimulationRunnerConfig,
        *,
        run_id: RunId | None = None,
        factories: RunnerDependencyFactories | None = None,
    ) -> SimulationRunner:
        """Construct a fully wired runner from immutable configuration.

        Construction failure closes already-created providers/services in
        reverse order and never starts runtimes or exposes a partial runner.
        """
        if type(config) is not SimulationRunnerConfig:
            raise TypeError("from_config requires SimulationRunnerConfig")

        deps = factories if factories is not None else RunnerDependencyFactories()
        if config.persistence.durable and (
            deps.run_repository is None or deps.journal is None
        ):
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.DURABLE_UNSUPPORTED,
                stage="persistence",
            )
        if (
            config.persistence.durable
            and config.hierarchical_scheduler is not None
            and config.event_driven_cognition is None
        ):
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="hierarchical_scheduler_requires_wake_policy",
            )

        resolved_criteria: tuple[object, ...] = ()
        if config.generational_run is not None:
            requested = tuple(
                sorted(
                    config.generational_run.experiment_criteria,
                    key=lambda item: item.identity,
                )
            )
            factory = deps.criterion_factory
            resolved: list[object] = []
            for criterion_spec in requested:
                if factory is None:
                    raise RunnerConstructionError(
                        RunnerConstructionErrorCode.INVALID_CONFIG,
                        stage="criterion",
                    )
                criterion = factory(criterion_spec)  # type: ignore[operator]
                if (
                    getattr(criterion, "criterion_id", None)
                    != criterion_spec.criterion_id
                    or getattr(criterion, "version", None) != criterion_spec.version
                ):
                    raise RunnerConstructionError(
                        RunnerConstructionErrorCode.INVALID_CONFIG,
                        stage="criterion",
                    )
                resolved.append(criterion)
            resolved_criteria = tuple(resolved)

        created_closables: list[AsyncCloseable] = []
        created_agents: list[_AgentBundle] = []
        stage = "validate"

        try:
            enabled_flags = config.capability_flags.enabled_names()
            owned_enabled = config.capability_flags.owned_enabled_names()
            unimplemented_flags = config.capability_flags.unimplemented_enabled_names()
            v3_enabled_flags = config.v3_capability_flags.enabled_names()
            v3_unimplemented = config.v3_capability_flags.unimplemented_enabled_names()
            v4_enabled_flags = config.v4_capability_flags.enabled_names()
            v4_unimplemented = config.v4_capability_flags.unimplemented_enabled_names()
            _LOG.debug(
                "runner_construction_start schema_version=%s agent_count=%s "
                "mortality_mode=%s durable=%s capability_flag_count=%s "
                "enabled_flag_count=%s owned_enabled_flag_count=%s "
                "unimplemented_flag_count=%s owned_enabled_flags=%s "
                "unimplemented_flags=%s v3_enabled_flag_count=%s "
                "v3_unimplemented_flag_count=%s v4_enabled_flag_count=%s "
                "v4_unimplemented_flag_count=%s",
                config.schema_version,
                len(config.agents),
                config.mortality_mode.value,
                config.persistence.durable,
                len(_V2_CAPABILITY_FLAG_NAMES),
                len(enabled_flags),
                len(owned_enabled),
                len(unimplemented_flags),
                ",".join(owned_enabled) if owned_enabled else "",
                ",".join(unimplemented_flags) if unimplemented_flags else "",
                len(v3_enabled_flags),
                len(v3_unimplemented),
                len(v4_enabled_flags),
                len(v4_unimplemented),
            )
            _LOG.info("runner_v4_owned_flags count=%s", len(V4_OWNED_CAPABILITY_FLAGS))
            if unimplemented_flags:
                _LOG.error(
                    "runner_construction_capability_unimplemented "
                    "schema_version=%s flag_count=%s unimplemented_flags=%s "
                    "reason_code=%s",
                    config.schema_version,
                    len(unimplemented_flags),
                    ",".join(unimplemented_flags),
                    RunnerConstructionErrorCode.CAPABILITY_UNIMPLEMENTED.value,
                )
                raise RunnerConstructionError(
                    RunnerConstructionErrorCode.CAPABILITY_UNIMPLEMENTED,
                    stage="capability_flags",
                )
            if v3_unimplemented:
                _LOG.error(
                    "runner_construction_v3_capability_unimplemented "
                    "schema_version=%s flag_count=%s unimplemented_flags=%s "
                    "reason_code=%s",
                    config.schema_version,
                    len(v3_unimplemented),
                    ",".join(v3_unimplemented),
                    RunnerConstructionErrorCode.CAPABILITY_UNIMPLEMENTED.value,
                )
                raise RunnerConstructionError(
                    RunnerConstructionErrorCode.CAPABILITY_UNIMPLEMENTED,
                    stage="v3_capability_flags",
                )
            if v4_unimplemented:
                _LOG.error(
                    "runner_construction_v4_capability_unimplemented "
                    "schema_version=%s flag_count=%s unimplemented_flags=%s "
                    "reason_code=%s",
                    config.schema_version,
                    len(v4_unimplemented),
                    ",".join(v4_unimplemented),
                    RunnerConstructionErrorCode.CAPABILITY_UNIMPLEMENTED.value,
                )
                raise RunnerConstructionError(
                    RunnerConstructionErrorCode.CAPABILITY_UNIMPLEMENTED,
                    stage="v4_capability_flags",
                )
            if (
                config.v4_capability_flags.organized_conflict
                and not config.v4_capability_flags.diplomacy
            ):
                _LOG.error(
                    "runner_construction_v4_prerequisite_missing "
                    "schema_version=%s stage=v4_capability_flags reason_code=%s "
                    "context=organized_conflict",
                    config.schema_version,
                    RunnerConstructionErrorCode.V4_PREREQUISITE_MISSING.value,
                )
                raise RunnerConstructionError(
                    RunnerConstructionErrorCode.V4_PREREQUISITE_MISSING,
                    stage="v4_capability_flags",
                )

            stage = "physical_rules"
            physical_rules = config.resolve_physical_rules()

            stage = "run_config"
            run_config = SimulationRunConfig(
                seed=config.seed,
                physical_rules=physical_rules,
                derivation_version=config.derivation_version,
                stochastic_identity=config.stochastic_identity,
            )
            resolved_run_id = (
                run_id if run_id is not None else derive_run_id(run_config)
            )
            if type(resolved_run_id) is not RunId:
                raise TypeError("run_id must be RunId")
            if config.event_driven_cognition is not None and config.persistence.durable:
                journal = deps.journal
                assert journal is not None
                try:
                    prior_commit = await journal.get_tick_commit(
                        resolved_run_id, Tick(0)
                    )
                except Exception:
                    raise RunnerConstructionError(
                        RunnerConstructionErrorCode.FINALIZATION_RECOVERY_REQUIRED,
                        stage="event_driven_cold_resume",
                    ) from None
                if prior_commit is not None:
                    raise RunnerConstructionError(
                        RunnerConstructionErrorCode.FINALIZATION_RECOVERY_REQUIRED,
                        stage="event_driven_cold_resume",
                    )

            stage = "bootstrap"
            registrations = config.ordered_registrations()
            disease_bootstrap_state = build_disease_bootstrap_state(config)
            if disease_bootstrap_state is not None:
                assert config.disease_mechanics is not None
                _LOG.info(
                    "runner_construction_disease_channel founder_count=%s "
                    "latent_ticks=%s schema_version=%s",
                    len(disease_bootstrap_state),
                    config.disease_mechanics.latent_ticks,
                    config.schema_version,
                )
            ecological_bootstrap = build_initial_ecological_resources(config)
            ecological_rows = None
            ecological_digest = None
            if ecological_bootstrap is not None:
                ecological_rows, ecological_digest = ecological_bootstrap
                assert config.ecological_resources is not None
                _LOG.info(
                    "runner_construction_ecology_channel managed_count=%s "
                    "schema_version=%s",
                    len(ecological_rows),
                    config.schema_version,
                )
            disaster_bootstrap_state = None
            if config.disasters is not None and config.v4_capability_flags.disasters:
                from simulation.disasters_config import policy_sha256_for_disasters
                from world._disasters import DisasterState

                disaster_bootstrap_state = DisasterState(
                    policy_sha256=policy_sha256_for_disasters(config.disasters),
                    overexploitation_active=config.overexploitation is not None,
                    applied_rule_ids=(),
                )
                _LOG.info(
                    "runner_construction_disasters_channel rule_count=%s "
                    "schema_version=%s",
                    len(config.disasters.rules),
                    config.schema_version,
                )
            bootstrap = WorldBootstrap(
                world_id=config.scenario.world_id,
                revision=config.scenario.revision,
                locations=config.scenario.locations,
                items=config.scenario.items,
                resources=config.scenario.resources,
                bodies=config.scenario.bodies,
                weather=config.scenario.weather,
                artifacts=config.scenario.artifacts,
                registrations=registrations,
                instrument_states=(
                    ()
                    if config.measurement_instruments is None
                    else config.measurement_instruments.instruments
                ),
                measurement_references=(
                    ()
                    if config.measurement_instruments is None
                    else config.measurement_instruments.references
                ),
                regions_migration=config.regions_migration,
                disease_state=disease_bootstrap_state,
                ecological_resources=ecological_rows,
                ecological_policy_digest=ecological_digest,
                disaster_state=disaster_bootstrap_state,
            )
            translator = registration_translator(bootstrap)
            _validate_registration_ownership(config, bootstrap)

            stage = "provider"
            credentials = deps.resolve_credentials(config.provider)
            model_router = _model_router_for(config)
            replay_guard = _replay_guard_for(config)
            provider = deps.create_provider(
                config.provider,
                credentials,
                model_router=model_router,
                integrity_guard=replay_guard,
            )
            created_closables.append(provider)
            _LOG.debug(
                "runner_provider_created adapter_kind=%s recording_policy=%s",
                config.provider.adapter_kind.value,
                config.provider.recording_policy.value,
            )

            stage = "engine"
            skill_ids = tuple(
                agent.entity_id
                for agent in config.agents
                if agent.cognition.skill_learning_mode
                is SkillLearningMode.DETERMINISTIC
            )
            skill_kwargs: dict[str, object] = {}
            if skill_ids:
                rate_spec = config.agents[0].cognition
                skill_kwargs = {
                    "skill_policy": objective_skill_policy(
                        practice_rate=rate_spec.practice_rate,
                        success_rate=rate_spec.success_rate,
                        failure_rate=rate_spec.failure_rate,
                        instruction_rate=rate_spec.instruction_rate,
                        observation_rate=rate_spec.observation_rate,
                        probability_gain=rate_spec.probability_gain,
                        efficiency_gain=rate_spec.efficiency_gain,
                    ),
                    "skill_entity_ids": skill_ids,
                }
            teaching_ids = frozenset(
                agent.entity_id
                for agent in config.agents
                if agent.cognition.teaching_interaction_mode
                is TeachingInteractionMode.DETERMINISTIC
            )
            teaching_kwargs: dict[str, object] = {}
            if teaching_ids:
                rate_spec = config.agents[0].cognition
                teaching_kwargs = {
                    "teaching_policy": teaching_interaction_policy(
                        demonstration_rate=rate_spec.demonstration_rate,
                        practice_together_rate=rate_spec.practice_together_rate,
                        offer_window=rate_spec.offer_window,
                        belief_explain_rate=rate_spec.belief_explain_rate,
                        explain_low_below=rate_spec.explain_low_below,
                        explain_high_at=rate_spec.explain_high_at,
                        teaching_response_weight=rate_spec.teaching_response_weight,
                        allow_provider=False,
                    ),
                    "teaching_entity_ids": teaching_ids,
                }
            catalog = config.agents[0].cognition.production_catalog
            production_catalog = catalog if catalog.recipe_count > 0 else None
            durable_records_active = config.durable_records is not None
            knowledge_repositories_active = config.knowledge_repositories is not None
            knowledge_genealogy_active = config.knowledge_genealogy is not None
            artifacts_active = (
                bool(bootstrap.artifacts)
                or config.artifacts_enabled
                or durable_records_active
                or knowledge_repositories_active
            )
            if durable_records_active and not (
                bool(bootstrap.artifacts) or config.artifacts_enabled
            ):
                _LOG.debug(
                    "durable_artifacts_enabled_for_channel "
                    "durable_records_active=%s artifacts_enabled=%s",
                    True,
                    True,
                )
            if knowledge_repositories_active and not (
                bool(bootstrap.artifacts) or config.artifacts_enabled
            ):
                _LOG.debug(
                    "repository_artifacts_enabled_for_channel "
                    "knowledge_repositories_active=%s artifacts_enabled=%s",
                    True,
                    True,
                )
            lifecycle_channel = (
                config.v3_capability_flags.generational_population
                and config.population_lifecycle is not None
            )
            kinship_channel = (
                config.v3_capability_flags.kinship_inheritance
                and config.kinship is not None
            )
            dependency_care_channel = config.dependency_care is not None
            lifecycle_records: tuple[AgentLifecycleRecord, ...] = ()
            if lifecycle_channel:
                assert config.population_lifecycle is not None
                from simulation.runner_models import seed_bootstrap_lifecycle_records

                lifecycle_records = seed_bootstrap_lifecycle_records(
                    registrations=registrations,
                    spec=config.population_lifecycle,
                    run_config=run_config,
                    run_id=resolved_run_id.value,
                    world_id=config.scenario.world_id.value,
                )
            travel_network_active = (
                config.v4_capability_flags.infrastructure_networks
                and config.regions_migration is not None
            )
            engine = WorldEngine(
                config=run_config,
                bootstrap=bootstrap,
                run_id=resolved_run_id,
                production_catalog=production_catalog,
                environmental_dynamics=config.environmental_dynamics,
                artifacts_enabled=artifacts_active,
                population_lifecycle=(
                    config.population_lifecycle if lifecycle_channel else None
                ),
                lifecycle_records=lifecycle_records if lifecycle_channel else None,
                new_agent_initialization=(
                    config.new_agent_initialization
                    if (
                        lifecycle_channel
                        and schema_supports_explicit_new_agent_initialization(
                            config.schema_version
                        )
                        and config.new_agent_initialization is not None
                    )
                    else None
                ),
                kinship_spec=config.kinship if kinship_channel else None,
                dependency_care_spec=(
                    config.dependency_care if dependency_care_channel else None
                ),
                durable_records_spec=(
                    config.durable_records if durable_records_active else None
                ),
                knowledge_repositories_spec=(
                    config.knowledge_repositories
                    if knowledge_repositories_active
                    else None
                ),
                experiment_laws=(
                    config.bounded_experimentation.laws
                    if config.bounded_experimentation is not None
                    else None
                ),
                possession_succession_active=config.possession_succession is not None,
                structured_commitments_active=config.structured_commitments is not None,
                structured_commitments_horizon=(
                    8
                    if config.structured_commitments is None
                    else config.structured_commitments.horizon_ticks
                ),
                subjective_valuation_active=config.subjective_valuation is not None,
                subjective_valuation_horizon=(
                    8
                    if config.subjective_valuation is None
                    else config.subjective_valuation.horizon_ticks
                ),
                subjective_valuation_max_bundle=(
                    8
                    if config.subjective_valuation is None
                    else config.subjective_valuation.max_bundle
                ),
                resource_exchange_profile_active=(
                    config.resource_exchange_profile is not None
                ),
                collective_projects_active=config.collective_projects is not None,
                collective_projects_idle_ticks=(
                    4
                    if config.collective_projects is None
                    else config.collective_projects.idle_ticks
                ),
                public_goods_active=config.public_goods is not None,
                public_goods_decay_millis=(
                    0
                    if config.public_goods is None
                    else config.public_goods.decay_millis
                ),
                cultural_contact_active=(
                    config.cultural_contact is not None
                    and config.cultural_contact.enabled
                ),
                infrastructure_networks_active=(
                    config.v4_capability_flags.infrastructure_networks
                ),
                travel_network_active=travel_network_active,
                supply_chains_active=(config.v4_capability_flags.supply_chains),
                skill_policy=skill_kwargs.get("skill_policy"),
                skill_entity_ids=skill_ids or None,
                teaching_policy=teaching_kwargs.get("teaching_policy"),
                teaching_entity_ids=tuple(
                    sorted(teaching_ids, key=lambda item: getattr(item, "value", ""))
                )
                if teaching_ids
                else None,
                disease_mechanics=(
                    config.disease_mechanics
                    if config.v4_capability_flags.epidemics
                    else None
                ),
                ecological_resources=(
                    config.ecological_resources
                    if config.v4_capability_flags.ecological_feedback
                    else None
                ),
                overexploitation_active=config.overexploitation is not None,
                disasters=(
                    config.disasters if config.v4_capability_flags.disasters else None
                ),
            )
            _LOG.debug(
                "artifact_write_pair_inputs artifacts_active=%s "
                "seed_artifact_count=%s artifacts_enabled=%s",
                artifacts_active,
                len(bootstrap.artifacts),
                config.artifacts_enabled,
            )
            _LOG.debug(
                "runner_construction_lifecycle_channel lifecycle_channel=%s "
                "bootstrap_lifecycle_record_count=%s owned_v3_flags=%s",
                "on" if lifecycle_channel else "off",
                len(lifecycle_records),
                ",".join(config.v3_capability_flags.owned_enabled_names()),
            )
            from simulation.new_agent_initialization import (
                default_new_agent_initialization_spec,
            )

            if not lifecycle_channel:
                new_agent_init_mode = "off"
                species_defaults_id = "-"
            elif config.new_agent_initialization is None:
                new_agent_init_mode = "default"
                species_defaults_id = (
                    default_new_agent_initialization_spec().species_defaults_id
                )
            else:
                default_payload = (
                    default_new_agent_initialization_spec().canonical_payload()
                )
                explicit = config.new_agent_initialization.canonical_payload()
                new_agent_init_mode = "default" if explicit == default_payload else "on"
                species_defaults_id = (
                    config.new_agent_initialization.species_defaults_id
                )
            _LOG.info(
                "runner_construction_new_agent_init new_agent_init=%s "
                "species_defaults_id=%s schema_version=%s",
                new_agent_init_mode,
                species_defaults_id,
                config.schema_version,
            )
            developmental_learning_active = config.developmental_learning is not None
            if developmental_learning_active:
                assert config.developmental_learning is not None
                _LOG.info(
                    "runner_construction_developmental_learning "
                    "developmental_learning_active=%s domain_count=%s source_count=%s",
                    True,
                    len(config.developmental_learning.enabled_domains),
                    len(config.developmental_learning.enabled_sources),
                )
            else:
                _LOG.info(
                    "runner_construction_developmental_learning "
                    "developmental_learning_active=%s domain_count=%s source_count=%s",
                    False,
                    0,
                    0,
                )
            if config.historical_memory_layers is not None:
                _LOG.info(
                    "historical_memory_layers_enabled schema_version=%s "
                    "max_communicative_hops=%s witness_definition=%s",
                    config.schema_version,
                    config.historical_memory_layers.max_communicative_hops,
                    config.historical_memory_layers.witness_definition,
                )
            else:
                _LOG.debug(
                    "historical_memory_layers_skip schema_version=%s "
                    "historical_memory_layers_present=%s",
                    config.schema_version,
                    False,
                )
            if durable_records_active:
                assert config.durable_records is not None
                _LOG.info(
                    "durable_records_enabled schema_version=%s genre_count=%s "
                    "default_fidelity=%s tombstone_on_destroy=%s",
                    config.schema_version,
                    len(config.durable_records.enabled_genres),
                    config.durable_records.copy_fidelity_policy.default_fidelity,
                    config.durable_records.integrity_policy.tombstone_on_destroy,
                )
            else:
                _LOG.debug(
                    "durable_records_skip schema_version=%s durable_records_present=%s",
                    config.schema_version,
                    False,
                )
            if knowledge_repositories_active:
                assert config.knowledge_repositories is not None
                _LOG.info(
                    "knowledge_repositories_enabled schema_version=%s "
                    "max_repositories=%s neglect_ticks=%s default_access_mode=%s",
                    config.schema_version,
                    config.knowledge_repositories.capacity_policy.max_repositories,
                    config.knowledge_repositories.maintenance_policy.neglect_ticks,
                    config.knowledge_repositories.access_policy.default_access_mode,
                )
            else:
                _LOG.debug(
                    "knowledge_repositories_skip schema_version=%s "
                    "knowledge_repositories_present=%s",
                    config.schema_version,
                    False,
                )
            if knowledge_genealogy_active:
                assert config.knowledge_genealogy is not None
                compose = config.knowledge_genealogy.uptake_compose
                _LOG.info(
                    "knowledge_genealogy_enabled schema_version=%s "
                    "max_entries=%s max_hop_depth=%s "
                    "compose_teaching=%s compose_imitation=%s "
                    "compose_written_record=%s compose_reconstruction=%s "
                    "compose_developmental=%s compose_independent_discovery=%s",
                    config.schema_version,
                    config.knowledge_genealogy.lineage_policy.max_entries_per_owner,
                    config.knowledge_genealogy.lineage_policy.max_hop_depth,
                    compose.teaching,
                    compose.imitation,
                    compose.written_record,
                    compose.reconstruction,
                    compose.developmental,
                    compose.independent_discovery,
                )
            else:
                _LOG.debug(
                    "knowledge_genealogy_skip schema_version=%s "
                    "knowledge_genealogy_present=%s",
                    config.schema_version,
                    False,
                )

            stage = "agents"
            memory_run_id = MemoryRunId(resolved_run_id.value)
            scoring_policy = _default_scoring_policy()
            allow_provider = _llm_assisted_provider_bound(config.provider)
            reconstruction_policy = _default_reconstruction_policy(
                allow_provider=allow_provider
            )
            reconstructor = _reconstructor_for(config.provider, provider)
            counterpart = _counterpart_resolver(translator)
            runtimes: list[AgentRuntime] = []
            cognition_trace_repository: CognitionTraceRepository = (
                select_cognition_trace_repository(
                    enabled=config.cognition_trace.enabled,
                    durable=deps.cognition_trace_repository,
                )
            )
            if config.cognition_trace.enabled:
                _LOG.info(
                    "runner_cognition_trace_enabled detail=%s "
                    "sample_every_n_ticks=%s max_bytes_per_invocation=%s",
                    config.cognition_trace.detail.value,
                    config.cognition_trace.sample_every_n_ticks,
                    config.cognition_trace.max_bytes_per_invocation,
                )

            for ordinal, agent_spec in enumerate(config.agents):
                stage = f"agent:{ordinal}"
                owner = agent_spec.agent_id
                if translator.to_entity_id(owner) != agent_spec.entity_id:
                    raise RunnerConstructionError(
                        RunnerConstructionErrorCode.OWNERSHIP,
                        stage=stage,
                    )
                scope = MemoryScope(run_id=memory_run_id, owner_id=owner)
                memory_service = deps.create_memory_service(
                    scope, reconstructor=reconstructor
                )
                belief_service = deps.create_belief_service(scope)
                relationship_service = deps.create_relationship_service(owner)
                owner_bundle = deps.create_subjective_bundle(
                    scope,
                    memory_service=memory_service,
                    belief_service=belief_service,
                    relationship_service=relationship_service,
                )
                # Legacy Belief store remains available for WRITE_BELIEF intents only.
                legacy_beliefs = BeliefStore(owner)
                loop_config = _cognition_config_for(
                    agent_spec.cognition,
                    mortality_mode=config.mortality_mode,
                    capability_flags=config.capability_flags,
                    generational_narratives=config.generational_narratives,
                    organizations_enabled=(config.v4_capability_flags.organizations),
                    formal_rules_enabled=(config.v4_capability_flags.formal_rules),
                    science_enabled=(config.v4_capability_flags.science),
                    legal_disputes_enabled=(config.v4_capability_flags.legal_disputes),
                    diplomacy_enabled=(config.v4_capability_flags.diplomacy),
                    organized_conflict_enabled=(
                        config.v4_capability_flags.organized_conflict
                    ),
                    supply_chains_active=(config.v4_capability_flags.supply_chains),
                    markets_enabled=(config.v4_capability_flags.markets_credit),
                    structured_commitments_active=(
                        config.structured_commitments is not None
                    ),
                    subjective_valuation_active=(
                        config.subjective_valuation is not None
                    ),
                    durable_records_active=(config.durable_records is not None),
                    regional_migration_mode=(
                        None
                        if config.regions_migration is None
                        else config.regions_migration.cognition_mode.value
                    ),
                    multi_polity_migration_enabled=(
                        config.v3_capability_flags.multi_polity_migration
                    ),
                    routed_tasks=_routed_tasks_for(config),
                )
                memory_retriever = _memory_retriever_for(
                    agent_spec.cognition.memory_mode,
                    memory_service=memory_service,
                    scoring_policy=scoring_policy,
                    reconstruction_policy=reconstruction_policy,
                    belief_reader=None,
                    emotion_bias=(
                        loop_config.emotional_state_mode
                        is CognitionEmotionalStateMode.ENABLED
                    ),
                    destination_memory_limit=(
                        config.regions_migration.destination_memory_limit
                        if config.regions_migration is not None
                        and config.regions_migration.cognition_mode.value
                        == "deterministic"
                        else 0
                    ),
                    destination_hop_limit=(
                        1
                        if config.regions_migration is None
                        else config.regions_migration.destination_hop_limit
                    ),
                )
                cognitive_loop = build_cognitive_loop(
                    loop_config,
                    memory=memory_retriever,
                    routed_task_provider=provider,
                    routed_tasks=_routed_tasks_for(config),
                    regional_migration_cognition_mode=(
                        "disabled"
                        if config.regions_migration is None
                        else config.regions_migration.cognition_mode.value
                    ),
                    regional_migration_hop_limit=(
                        1
                        if config.regions_migration is None
                        else config.regions_migration.destination_hop_limit
                    ),
                    resolve_counterpart=counterpart,
                    identity_history=owner_bundle.semantic_belief_reader.history,
                    consolidation_selector=_consolidation_selector_for(
                        config.provider,
                        provider,
                        loop_config.consolidation_mode,
                    ),
                    reflection_selector=_reflection_selector_for(
                        config.provider,
                        provider,
                        loop_config.reflection_mode,
                    ),
                    **_channel_loop_kwargs(config),
                )
                agent = Agent(
                    agent_id=owner,
                    name=(
                        agent_spec.name if agent_spec.name is not None else owner.value
                    ),
                    goals=agent_spec.initial_goals,
                    drives=agent_spec.cognition.resolve_drive_profile(),
                )
                runtime = AgentRuntime(
                    agent=agent,
                    translator=translator,
                    cognitive_loop=cognitive_loop,
                    memory_reader=owner_bundle.memory_reader,
                    memory_writer=MemoryStore(owner),
                    belief_reader=legacy_beliefs,
                    belief_writer=legacy_beliefs,
                    memory_service=memory_service,
                    semantic_belief_reader=owner_bundle.semantic_belief_reader,
                    relationship_reader=owner_bundle.relationship_reader,
                    subjective_state=owner_bundle.commit_service,
                    run_id=resolved_run_id,
                    cognition_trace_repository=cognition_trace_repository,
                    cognition_trace_spec=config.cognition_trace,
                    scientific_evidence=deps.scientific_evidence,
                    replay_integrity_guard=replay_guard,
                    routed_trace_enabled=config.model_routing is not None,
                )
                bundle = _AgentBundle(
                    runtime=runtime,
                    bundle=owner_bundle,
                    memory_service=memory_service,
                    belief_service=belief_service,
                    relationship_service=relationship_service,
                    subjective_state=owner_bundle.commit_service,
                    memory_retriever=memory_retriever,
                )
                created_agents.append(bundle)
                runtimes.append(runtime)
                _LOG.debug(
                    "runner_agent_constructed ordinal=%s memory_mode=%s "
                    "imagination_mode=%s mortality_mode=%s "
                    "emotional_state_mode=%s short_term_emotional_state=%s "
                    "identity_mode=%s extended_self_model=%s "
                    "world_model_mode=%s predictive_world_model=%s "
                    "allow_provider=%s",
                    ordinal,
                    agent_spec.cognition.memory_mode.value,
                    agent_spec.cognition.imagination_mode.value,
                    config.mortality_mode.value,
                    loop_config.emotional_state_mode.value,
                    config.capability_flags.short_term_emotional_state,
                    loop_config.identity_mode.value,
                    config.capability_flags.extended_self_model,
                    loop_config.world_model_mode.value,
                    config.capability_flags.predictive_world_model,
                    allow_provider,
                )

            diagnostics = build_runner_diagnostics(config)
            fields = describe_runner_config(diagnostics)
            durable_service: PersistentSimulationService | None = None
            bootstrap_snapshot = _bootstrap_snapshot(engine)
            if config.persistence.durable:
                stage = "durable_create_run"
                assert deps.run_repository is not None
                assert deps.journal is not None
                await deps.run_repository.create_run(
                    RunCreateRequest(
                        run_id=resolved_run_id,
                        world_id=bootstrap.world_id,
                        seed=run_config.seed,
                        config=run_config,
                        derivation_version=(
                            run_config.derivation_version or DERIVATION_VERSION_V3
                        ),
                        event_schema_version=bootstrap_snapshot.event_schema_version,
                        projector_version=PROJECTOR_VERSION,
                        persistence_codec_version=(
                            bootstrap_snapshot.persistence_codec_version
                        ),
                        bootstrap=bootstrap_snapshot,
                    )
                )
                durable_service = PersistentSimulationService(
                    engine,
                    deps.journal,
                    scheduler_config=config,
                )
                _LOG.info(
                    "runner_durable_service_ready run_id=%s",
                    resolved_run_id.value,
                )
            _LOG.info(
                "runner_constructed run_id=%s world_id=%s agent_count=%s "
                "config_fingerprint_prefix=%s scenario_fingerprint_prefix=%s "
                "cognition_fingerprint_prefix=%s rules_fingerprint_prefix=%s "
                "mortality_mode=%s durable=%s",
                resolved_run_id.value,
                bootstrap.world_id.value,
                len(runtimes),
                fields["config_fingerprint_prefix"],
                fields["scenario_fingerprint_prefix"],
                fields["cognition_fingerprint_prefix"],
                fields["rules_fingerprint_prefix"],
                config.mortality_mode.value,
                config.persistence.durable,
            )
            return cls(
                config=config,
                run_id=resolved_run_id,
                run_config=run_config,
                bootstrap=bootstrap,
                engine=engine,
                runtimes=runtimes,
                agents=created_agents,
                provider=provider,
                diagnostics=diagnostics,
                durable=durable_service,
                pending_finalizations=deps.pending_finalizations,
                factories=deps,
                criteria=resolved_criteria,
                boundary_observer=deps.boundary_observer,
                bootstrap_snapshot=bootstrap_snapshot,
                replay_integrity_guard=replay_guard,
            )
        except RunnerConstructionError:
            await _cleanup_created(created_closables, stage=stage)
            raise
        except Exception as exc:
            _LOG.error(
                "runner_construction_failed code=%s stage=%s error_type=%s",
                RunnerConstructionErrorCode.FACTORY_FAILED.value,
                stage,
                type(exc).__name__,
            )
            await _cleanup_created(created_closables, stage=stage)
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.FACTORY_FAILED,
                stage=stage,
            ) from exc

    @classmethod
    async def from_fork_checkpoint(
        cls,
        config: SimulationRunnerConfig,
        *,
        run_id: RunId,
        checkpoint: RunnerForkCheckpoint,
        restored_engine: WorldEngine,
        factories: RunnerDependencyFactories | None = None,
        cultural_sink: object | None = None,
        lineage_sink: object | None = None,
    ) -> SimulationRunner:
        """Build a child runner from complete fork state and a restored engine."""
        if type(config) is not SimulationRunnerConfig:
            raise TypeError("from_fork_checkpoint requires SimulationRunnerConfig")
        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        if type(checkpoint) is not RunnerForkCheckpoint:
            raise TypeError("checkpoint must be RunnerForkCheckpoint")
        if config.provider.recording_policy is not RecordingPolicy.DETERMINISTIC_FAKE:
            raise ForkCheckpointError(
                "fork_provider_unsupported",
                "only deterministic fake forks are supported",
            )
        if runner_config_fingerprint(config) != checkpoint.config_fingerprint:
            raise ForkCheckpointError(
                "fork_engine_mismatch", "config fingerprint mismatch"
            )
        if restored_engine.run_id != run_id:
            raise ForkCheckpointError("fork_engine_mismatch", "engine run mismatch")
        if restored_engine.tick != checkpoint.boundary_tick:
            raise ForkCheckpointError("fork_engine_mismatch", "engine tick mismatch")
        if restored_engine.revision != checkpoint.boundary_revision:
            raise ForkCheckpointError(
                "fork_engine_mismatch", "engine revision mismatch"
            )
        if tuple(restored_engine.ordered_registrations) != checkpoint.registrations:
            raise ForkCheckpointError("fork_roster_mismatch", "engine roster mismatch")
        try:
            scheduler = _validate_event_driven_checkpoint(
                config, restored_engine, checkpoint.runner_control
            )
        except ValueError:
            raise ForkCheckpointError(
                "event_driven_checkpoint_mismatch", "invalid scheduler state"
            ) from None

        deps = factories if factories is not None else RunnerDependencyFactories()
        if config.persistence.durable and deps.journal is None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.DURABLE_UNSUPPORTED, stage="persistence"
            )
        predecessor_commit_hash = None
        if config.persistence.durable and checkpoint.boundary_tick.value > 0:
            assert deps.journal is not None
            prefix_tick = Tick(checkpoint.boundary_tick.value - 1)
            commits = await deps.journal.list_tick_commits(
                run_id, from_tick=prefix_tick, to_tick=prefix_tick
            )
            if (
                len(commits) != 1
                or commits[0].run_id != run_id
                or commits[0].tick != prefix_tick
                or commits[0].resulting_tick != checkpoint.boundary_tick
                or commits[0].resulting_revision != checkpoint.boundary_revision
            ):
                raise ForkCheckpointError(
                    "fork_engine_mismatch", "durable child prefix missing or mismatched"
                )
            predecessor_commit_hash = commits[0].commit_hash
            _LOG.debug(
                "runner_fork_durable_prefix_bound run_id=%s boundary_tick=%s",
                run_id.value,
                checkpoint.boundary_tick.value,
            )
        replay_guard = _replay_guard_for(config)
        provider = deps.create_provider(
            config.provider,
            deps.resolve_credentials(config.provider),
            model_router=_model_router_for(config),
            integrity_guard=replay_guard,
        )
        resolved_criteria: tuple[object, ...] = ()
        if config.generational_run is not None:
            requested = tuple(
                sorted(
                    config.generational_run.experiment_criteria,
                    key=lambda item: item.identity,
                )
            )
            resolved: list[object] = []
            for criterion_spec in requested:
                if deps.criterion_factory is None:
                    await provider.close()
                    raise RunnerConstructionError(
                        RunnerConstructionErrorCode.INVALID_CONFIG,
                        stage="criterion",
                    )
                criterion = deps.criterion_factory(criterion_spec)  # type: ignore[operator]
                if (
                    getattr(criterion, "criterion_id", None)
                    != criterion_spec.criterion_id
                    or getattr(criterion, "version", None) != criterion_spec.version
                ):
                    await provider.close()
                    raise RunnerConstructionError(
                        RunnerConstructionErrorCode.INVALID_CONFIG,
                        stage="criterion",
                    )
                resolved.append(criterion)
            resolved_criteria = tuple(resolved)

        translators = restored_engine.registration_translator
        memory_run_id = MemoryRunId(run_id.value)
        scoring_policy = _default_scoring_policy()
        allow_provider = _llm_assisted_provider_bound(config.provider)
        reconstruction_policy = _default_reconstruction_policy(
            allow_provider=allow_provider
        )
        reconstructor = _reconstructor_for(config.provider, provider)
        counterpart = _counterpart_resolver(translators)
        cognition_trace_repository: CognitionTraceRepository = (
            select_cognition_trace_repository(
                enabled=config.cognition_trace.enabled,
                durable=deps.cognition_trace_repository,
            )
        )
        from simulation.new_agent_initialization import (
            default_new_agent_initialization_spec,
            species_defaults_for,
        )

        init_spec = config.new_agent_initialization
        if init_spec is None:
            init_spec = default_new_agent_initialization_spec()
        founder_specs = {spec.agent_id: spec for spec in config.agents}
        bundles: list[_AgentBundle] = []
        try:
            for registration in checkpoint.registrations:
                owner = registration.agent_id
                founder = founder_specs.get(owner)
                if founder is not None:
                    agent_spec = founder
                    drives = founder.cognition.resolve_drive_profile()
                    name = founder.name if founder.name is not None else owner.value
                    initial_goals = founder.initial_goals
                    mid_run = False
                else:
                    pack = species_defaults_for(
                        init_spec.species_defaults_id, agent_id=owner
                    )
                    agent_spec = AgentRunnerSpec(
                        agent_id=owner,
                        entity_id=registration.entity_id,
                        cognition=pack.cognition,
                        name=owner.value,
                        initial_goals=(),
                    )
                    drives = pack.drive_profile
                    name = owner.value
                    initial_goals = ()
                    mid_run = True
                bundles.append(
                    _construct_agent_bundle(
                        config=config,
                        agent_spec=agent_spec,
                        translator=translators,
                        provider=provider,
                        deps=deps,
                        memory_run_id=memory_run_id,
                        run_id=run_id,
                        cognition_trace_repository=cognition_trace_repository,
                        scoring_policy=scoring_policy,
                        reconstruction_policy=reconstruction_policy,
                        reconstructor=reconstructor,
                        counterpart=counterpart,
                        name=name,
                        drives=drives,
                        initial_goals=initial_goals,
                        mark_mid_run_admit=mid_run,
                        replay_integrity_guard=replay_guard,
                    )
                )
            run_config = SimulationRunConfig(
                seed=config.seed,
                physical_rules=config.resolve_physical_rules(),
                derivation_version=config.derivation_version,
                stochastic_identity=config.stochastic_identity,
            )
            durable_service = (
                PersistentSimulationService(
                    restored_engine,
                    deps.journal,
                    predecessor_commit_hash=predecessor_commit_hash,
                    scheduler_config=config,
                )
                if config.persistence.durable and deps.journal is not None
                else None
            )
            runner = cls(
                config=config,
                run_id=run_id,
                run_config=run_config,
                bootstrap=checkpoint.bootstrap,
                engine=restored_engine,
                runtimes=[bundle.runtime for bundle in bundles],
                agents=bundles,
                provider=provider,
                diagnostics=build_runner_diagnostics(config),
                durable=durable_service,
                pending_finalizations=deps.pending_finalizations,
                factories=deps,
                criteria=resolved_criteria,
                boundary_observer=deps.boundary_observer,
                bootstrap_snapshot=checkpoint.bootstrap_snapshot,
                replay_integrity_guard=replay_guard,
            )
            if cultural_sink is not None:
                runner.set_cultural_boundary_sink(cultural_sink)  # type: ignore[arg-type]
            if lineage_sink is not None:
                runner.set_lineage_boundary_sink(lineage_sink)
            for bundle in bundles:
                owner = bundle.runtime.agent_id
                owner_state = checkpoint.owner_state(owner)
                if not isinstance(bundle.bundle, ForkCapableSubjectiveOwnerBundle):
                    raise ForkCheckpointError(
                        "fork_state_unsupported", "owner bundle is not fork capable"
                    )
                await bundle.bundle.restore_fork_state(
                    owner_state, parent_scope=owner_state.scope
                )
                bundle.runtime.restore_fork_state(checkpoint.runtime_state(owner))
            runner._rebuild_active_ordinals()
            control = checkpoint.runner_control
            runner._ticks_committed = checkpoint.boundary_tick.value
            runner._finalized_tick_receipts = list(control.finalized_tick_receipts)
            runner._goal_transition_receipts = list(control.goal_transition_receipts)
            runner._cognition_counters = control.cognition_counters
            if scheduler is not None:
                runner._finalized_tick_ids = {
                    row.tick for row in control.finalized_tick_receipts
                }
                runner._event_driven_wake_states = dict(scheduler.rows)
                runner._event_driven_newly_bound = scheduler.newly_bound
            routine_state = control.routine_policy_state
            if routine_state is not None:
                runner._routine_states = dict(routine_state.rows)
            if control.generational_control_state is not None:
                gcs = control.generational_control_state
                runner._generational_progress = gcs.progress
                runner._population_accumulator = None
                runner._stop_evidence = gcs.stop_evidence
                runner._terminal_receipt = gcs.terminal_receipt
                runner._attempt_receipts = list(gcs.attempt_receipts)
                runner._finished_result = gcs.finished_result
                runner._published_boundaries = set(gcs.published_boundaries)
                runner._generational_boundary_stage = gcs.boundary_stage
                runner._criterion_decisions = {
                    (item.boundary_tick, item.criterion_id, item.version): item
                    for item in gcs.criterion_decisions
                }
            runner._started = True
            runner._cultural_capture_last_boundary = None
            if cultural_sink is not None:
                runner._publish_cultural_boundary_if_complete(
                    checkpoint.boundary_tick.value
                )
                if (
                    runner._cultural_capture_last_boundary
                    != checkpoint.boundary_tick.value
                ):
                    raise ForkCheckpointError(
                        "fork_boundary_not_finalized",
                        "baseline publication failed",
                    )
            if lineage_sink is not None:
                try:
                    await runner._publish_lineage_boundary_if_complete(
                        checkpoint.boundary_tick.value
                    )
                except Exception:
                    runner._mark_lineage_capture_failure(
                        checkpoint.boundary_tick.value, "capture_failed"
                    )
            _LOG.info(
                "runner_fork_constructed run_id=%s boundary_tick=%s owner_count=%s",
                run_id.value,
                checkpoint.boundary_tick.value,
                len(bundles),
            )
            return runner
        except Exception:
            await provider.close()
            raise

    def request_stop(self) -> None:
        """Request stop at the next fully finalized committed boundary."""
        if not self._config.stop_policy.allow_injected_stop:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="injected_stop",
            )
        self._injected_stop = True
        _LOG.info("runner_stop_requested run_id=%s", self._run_id.value)

    def set_intervention_arbiter(self, arbiter: object | None) -> None:
        if arbiter is not None and self._config.event_driven_cognition is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="event_driven_arbiter_unsupported",
            )
        if arbiter is not None and self._config.routine_policy is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="routine_arbiter_unsupported",
            )
        """Attach a trusted pre-admission intervention arbiter (experiments only)."""
        self._intervention_arbiter = arbiter

    def _acknowledge_arbiter(self, resolutions: Sequence[ActionResolution]) -> None:
        """Acknowledge one-shot arbiter status from committed resolutions."""
        arbiter = self._intervention_arbiter
        if arbiter is None:
            return
        acknowledge = getattr(arbiter, "acknowledge_resolutions", None)
        if callable(acknowledge):
            acknowledge(resolutions)
            return
        mark = getattr(arbiter, "mark_committed", None)
        if not callable(mark):
            return
        # Legacy arbiter path when acknowledge_resolutions is unavailable.
        for resolution in resolutions:
            if type(resolution) is not ActionResolution:
                continue
            accepted = resolution.status is ActionResolutionStatus.APPLIED
            mark(accepted=accepted)
            break

    def set_crash_hook(
        self,
        hook: Callable[[RunnerCrashPoint, int | None], None] | None,
    ) -> None:
        """Install a fault-injection hook for recovery tests (never production)."""
        self._crash_hook = hook

    def set_observation_sink(self, sink: ExperimentalObservationSink) -> None:
        """Replace the post-finalization observation sink."""
        if type(sink) is not ExperimentalObservationSink and not hasattr(
            sink, "deliver"
        ):
            raise TypeError("sink must implement deliver()")
        self._observation_sink = sink

    def _maybe_crash(
        self, point: RunnerCrashPoint, *, ordinal: int | None = None
    ) -> None:
        if self._crash_hook is None:
            return
        self._crash_hook(point, ordinal)

    def _ensure_started(self) -> None:
        if self._started:
            return
        for ordinal in self._active_ordinals:
            runtime = self._runtimes[ordinal]
            if runtime.status is AgentRuntimeStatus.CREATED:
                runtime.start()
        self._started = True
        _LOG.info(
            "runner_started run_id=%s agent_count=%s max_ticks=%s",
            self._run_id.value,
            len(self._runtimes),
            self._config.stop_policy.max_ticks,
        )
        _LOG.info(
            "[simulation.runner] prepare_parallel enabled=%s agent_count=%s",
            False,
            len(self._runtimes),
        )

    def _bind_developmental_entity_learning_rates(self, tick: int) -> None:
        """Publish objective learning_rate_by_entity into each cognitive loop."""
        if getattr(self._config, "developmental_learning", None) is None:
            return
        raw = self._engine.learning_rate_by_entity(tick=tick)
        rates = {entity_id.value: float(factor) for entity_id, factor in raw.items()}
        for ordinal in self._active_ordinals:
            runtime = self._runtimes[ordinal]
            binder = getattr(runtime, "bind_developmental_entity_learning_rates", None)
            if callable(binder):
                binder(rates)
        _LOG.debug(
            "developmental_entity_learning_rates_published run_id=%s tick=%s "
            "entity_count=%s",
            self._run_id.value,
            tick,
            len(rates),
        )

    async def run_tick(self) -> RunnerAttemptReceipt:
        """Observe, prepare, bind, commit, and finalize one tick."""
        if self._closed:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="closed",
            )
        if self._event_driven_attempt is not None:
            return self._event_driven_attempt.recovery_required()
        self._ensure_started()
        await self._publish_initial_cultural_boundary()
        self._publish_initial_commons_governance_boundary()
        await self._publish_initial_lineage_boundary()
        await self._publish_initial_civilization_boundary()
        if self._finished_result is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="finished_run",
            )
        if self._terminal_receipt is not None:
            return self._terminal_receipt
        if (
            self._config.generational_run is not None
            and self._generational_boundary_stage
            in {
                GenerationalBoundaryStage.OWNER_FINALIZATION_PENDING,
                GenerationalBoundaryStage.PUBLICATION_PENDING,
            }
        ):
            return RunnerAttemptReceipt(
                tick=max(0, self._ticks_committed - 1),
                status=RunnerAttemptStatus.ABORTED,
                submission_count=0,
                finalized_count=0,
                stop_reason=(RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED),
            )
        if self._ticks_committed >= self._config.stop_policy.max_ticks:
            return RunnerAttemptReceipt(
                tick=self._ticks_committed,
                status=RunnerAttemptStatus.ABORTED,
                submission_count=0,
                finalized_count=0,
                stop_reason=RunnerStopReasonCode.MAX_TICKS,
            )

        if self._event_driven_attempt is not None:
            return self._event_driven_attempt.recovery_required()
        hierarchical = self._config.hierarchical_scheduler
        if (
            hierarchical is not None
            and len(self._active_ordinals) > MAX_SCHEDULER_DECISION_ROWS
        ):
            _LOG.error(
                "hierarchical_scheduler_owner_limit run_id=%s live_owner_count=%s "
                "reason_code=scheduler_decision_too_many_rows",
                self._run_id.value,
                len(self._active_ordinals),
            )
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="hierarchical_scheduler_owner_limit",
            )
        batch = self._engine.observe()
        tick_value = batch.tick.value
        routine_slot = hierarchical is not None and hierarchical.routine_slot_due(
            tick_value
        )
        reflection_slot = hierarchical is not None and hierarchical.reflection_slot_due(
            tick_value
        )
        analytics_due = hierarchical is not None and hierarchical.analytics_due(
            tick_value
        )
        scheduler_rows: list[SchedulerOwnerDecision] = []
        _LOG.debug(
            "runner_tick_observe run_id=%s tick=%s registration_count=%s "
            "routine_slot=%s reflection_slot=%s analytics_due=%s",
            self._run_id.value,
            tick_value,
            len(self._runtimes),
            routine_slot,
            reflection_slot,
            analytics_due,
        )
        self._bind_developmental_entity_learning_rates(tick_value)

        pendings: list[PendingRuntimeFinalization] = []
        commands: list[FinalizationCommand] = []
        submissions: list[ActionSubmission] = []
        cognitive_lod_rows: list[CognitiveLodOwnerRow] = []
        scheduler = self._config.event_driven_cognition
        attempt = None
        civilization = self._civilization_capture
        stage_grounding = civilization is not None and civilization.wants_events()
        if civilization is not None:
            civilization.discard_staging()
        if stage_grounding and civilization is not None:
            active = set(self._active_ordinals)
            for ordinal, runtime in enumerate(self._runtimes):
                if ordinal in active:
                    continue
                observation = self._engine.observation_for(runtime.agent_id)
                civilization.stage_observation(runtime.agent_id.value, observation)

        routine_enabled = self._routine_enabled
        if scheduler is not None or routine_enabled:
            attempt = _EventDrivenAttempt(
                tick_value,
                batch.revision.value,
                self._event_driven_wake_states.copy(),
                pendings,
                commands,
                cognitive_lod_rows,
                routine_states=self._routine_states.copy(),
            )
            self._event_driven_attempt = attempt
        try:
            for ordinal in tuple(self._active_ordinals):
                runtime = self._runtimes[ordinal]
                owner = runtime.agent_id
                observation = self._engine.observation_for(owner)
                if stage_grounding and civilization is not None:
                    civilization.stage_observation(owner.value, observation)
                directive = None
                if self._cognitive_lod_resolver is not None:
                    directive = self._cognitive_lod_resolver.directive_for(
                        owner, tick_value
                    )
                if attempt is not None and runtime.observes_terminal(observation):
                    attempt.wake_states.pop(owner, None)
                    attempt.routine_states.pop(owner, None)
                    attempt.routine_screened.pop(owner, None)
                    attempt.routine_health.pop(owner, None)
                    attempt.terminal_owners.append(owner)
                    continue
                routine_state: RoutineOwnerState | None = None
                routine_queued_veto = False
                routine_relevant = False
                routine_cues: tuple[RoutineWakeCue, ...] = ()
                if hierarchical is not None and not reflection_slot:
                    due_interval = None
                else:
                    due_interval = runtime.scheduled_reflection_interval_if_due(
                        tick_value, directive
                    )
                reflection_due = due_interval is not None
                if routine_enabled and attempt is not None:
                    routine_state = attempt.routine_states.get(owner)
                    if routine_state is None:
                        routine_state = empty_routine_state(owner)
                    routine_state, routine_queued_veto = self._fold_routine_attempt(
                        attempt, owner, routine_state, observation
                    )
                    attempt.routine_states[owner] = routine_state
                    context = build_routine_context(
                        observation, tuple(runtime.agent.goals)
                    )
                    if context is not None:
                        attempt.routine_screened[owner] = context
                    body = observation.self_body
                    if body is not None:
                        attempt.routine_health[owner] = (
                            body.health.value,
                            body.symptom_cue == "unwell",
                        )
                    routine_relevant = (
                        routine_state.attempt is not None
                        or routine_queued_veto
                        or has_relevant_routine(routine_state, observation)
                    )
                reasons: tuple[WakeReason, ...] = ()
                if scheduler is not None and attempt is not None:
                    reasons, state = plan_owner_wake(
                        scheduler,
                        observation,
                        tuple(
                            (goal.goal_id, goal.status) for goal in runtime.agent.goals
                        ),
                        due_interval,
                        attempt.wake_states.get(owner),
                    )
                    attempt.wake_states[owner] = state
                    attempt.wake_counts.update(reasons)
                if (
                    routine_enabled
                    and routine_relevant
                    and routine_state is not None
                    and attempt is not None
                ):
                    escalation = screen_observation(
                        routine_state,
                        observation,
                        goals=tuple(runtime.agent.goals),
                        reflection_due=reflection_due,
                        previous_result_signal=routine_queued_veto,
                    )
                    routine_cues = escalation.wake_cues
                    for reason in escalation.reasons:
                        attempt.routine_reasons[reason.value] += 1
                reflection_admitted = True
                shortcut_allowed = True
                merged_reasons: tuple[SchedulerReason, ...] = ()
                if hierarchical is not None:
                    reason_rows = [SchedulerReason(reason.value) for reason in reasons]
                    if routine_slot:
                        reason_rows.append(SchedulerReason.ROUTINE_DUE)
                    reason_rows.extend(routine_wake_reason(cue) for cue in routine_cues)
                    merged_reasons = tuple(reason_rows)
                    if not merged_reasons:
                        if attempt is not None:
                            attempt.idle_count += 1
                        scheduler_rows.append(
                            SchedulerOwnerDecision(
                                owner_id=owner,
                                reasons=(),
                                dispatch=SchedulerDispatchClass.IDLE,
                                reflection_allowed=False,
                            )
                        )
                        continue
                    if attempt is not None:
                        wake_state = attempt.wake_states.get(owner)
                        if wake_state is not None:
                            # Every real invocation advances the combined cursor,
                            # even when only a periodic or routine cue woke it.
                            attempt.wake_states[owner] = replace(
                                wake_state,
                                last_invocation_tick=tick_value,
                            )
                    reflection_admitted = bool(
                        reflection_slot and runtime.reflection_allowed(directive)
                    )
                    shortcut_allowed = not (
                        bool(reasons) or bool(routine_cues) or reflection_admitted
                    )
                elif scheduler is not None and not reasons and not routine_cues:
                    if attempt is not None:
                        attempt.idle_count += 1
                    continue
                routine_directive = None
                if routine_enabled and routine_state is not None:
                    routine_directive = RoutineDirective(
                        routine_state,
                        reflection_due=reflection_due,
                        previous_result_signal=routine_queued_veto,
                        shortcut_allowed=shortcut_allowed,
                    )
                    if attempt is not None:
                        attempt.routine_eligible += 1
                reflection_allowed = (
                    True if hierarchical is None else reflection_admitted
                )
                if routine_directive is not None and directive is not None:
                    prepared = await runtime.prepare_observation(
                        observation,
                        token=batch.token,
                        fidelity_directive=directive,
                        routine_directive=routine_directive,
                        reflection_allowed=reflection_allowed,
                    )
                elif routine_directive is not None:
                    prepared = await runtime.prepare_observation(
                        observation,
                        token=batch.token,
                        routine_directive=routine_directive,
                        reflection_allowed=reflection_allowed,
                    )
                elif directive is not None:
                    prepared = await runtime.prepare_observation(
                        observation,
                        token=batch.token,
                        fidelity_directive=directive,
                        reflection_allowed=reflection_allowed,
                    )
                else:
                    prepared = await runtime.prepare_observation(
                        observation,
                        token=batch.token,
                        reflection_allowed=reflection_allowed,
                    )
                if type(prepared) is not PreparedObservation:
                    _LOG.debug(
                        "runner_agent_terminal_skip run_id=%s tick=%s ordinal=%s",
                        self._run_id.value,
                        tick_value,
                        ordinal,
                    )
                    continue
                effective = None
                arbiter = self._intervention_arbiter
                if arbiter is not None:
                    maybe = getattr(arbiter, "maybe_replace", None)
                    if callable(maybe):
                        proposed = prepared.proposal.proposed_command
                        decision = maybe(
                            tick=tick_value,
                            agent_id=runtime.agent_id,
                            proposed_command=proposed,
                        )
                        effective = _unwrap_arbiter_decision(decision)
                pending = await runtime.bind_effective_command(
                    prepared, effective_command=effective
                )
                proposal = prepared.proposal
                if hierarchical is not None:
                    if proposal.routine_policy:
                        scheduler_rows.append(
                            SchedulerOwnerDecision(
                                owner_id=owner,
                                reasons=(SchedulerReason.ROUTINE_DUE,),
                                dispatch=SchedulerDispatchClass.ROUTINE_SHORTCUT,
                                reflection_allowed=False,
                            )
                        )
                    else:
                        scheduler_rows.append(
                            SchedulerOwnerDecision(
                                owner_id=owner,
                                reasons=merged_reasons,
                                dispatch=SchedulerDispatchClass.ORDINARY,
                                reflection_allowed=reflection_admitted,
                            )
                        )
                if (
                    routine_enabled
                    and attempt is not None
                    and proposal.routine_attempt is not None
                ):
                    if pending.submission.command == proposal.proposed_command:
                        attempt.routine_attempts[owner] = (
                            len(submissions),
                            proposal.routine_attempt,
                        )
                    elif proposal.routine_policy:
                        staged = attempt.routine_states.get(owner)
                        if staged is None:
                            staged = empty_routine_state(owner)
                        attempt.routine_states[owner] = record_attempt_outcome(
                            staged,
                            proposal.routine_attempt,
                            RoutineOutcomeKind.REJECTED,
                        )
                        attempt.routine_vetoes[owner] = True
                if routine_enabled and attempt is not None:
                    attempt.routine_flags[owner] = proposal.routine_policy
                    if proposal.routine_policy:
                        attempt.routine_shortcuts += 1
                if directive is not None and self._cognitive_lod_sink is not None:
                    cognitive_lod_rows.append(
                        CognitiveLodOwnerRow(
                            agent_id=runtime.agent_id,
                            level=directive.level,
                            expanded_pass_due=directive.expanded_pass_due,
                        )
                    )
                pendings.append(pending)
                command = pending.to_finalization_command(run_id=self._run_id)
                assert type(command) is FinalizationCommand
                commands.append(command)
                submissions.append(pending.submission)
            if stage_grounding and civilization is not None:
                civilization.complete_staging()

            if hierarchical is not None and attempt is not None:
                schedule_sha256 = self._scheduler_schedule_sha256
                if schedule_sha256 is None:
                    raise RunnerConstructionError(
                        RunnerConstructionErrorCode.INVALID_CONFIG,
                        stage="hierarchical_scheduler_digest_missing",
                    )
                decision = SchedulerTickDecision(
                    tick=tick_value,
                    schedule_sha256=schedule_sha256,
                    analytics_due=analytics_due,
                    owners=tuple(scheduler_rows),
                )
                validate_scheduler_tick_decision(
                    decision,
                    hierarchical,
                    expected_schedule_sha256=schedule_sha256,
                )
                attempt.scheduler_decision = decision
                _LOG.debug(
                    "hierarchical_scheduler_decision_staged run_id=%s tick=%s "
                    "rows=%s idle=%s analytics_due=%s",
                    self._run_id.value,
                    tick_value,
                    len(decision.owners),
                    attempt.idle_count,
                    analytics_due,
                )

            if self._pending_finalizations is not None:
                for command in commands:
                    await self._pending_finalizations.append_pending(
                        _pending_record_from_command(command)
                    )
                    _LOG.debug(
                        "runner_pending_recorded run_id=%s tick=%s "
                        "invocation_id=%s codec_version=%s",
                        self._run_id.value,
                        tick_value,
                        command.invocation_id,
                        command.codec_version,
                    )

            self._maybe_crash(RunnerCrashPoint.BEFORE_OBJECTIVE_COMMIT)
            if attempt is not None:
                attempt.commit_entered = True
            if attempt is not None and self._durable is not None:
                attempt.durable_commit_task = asyncio.create_task(
                    self._commit_tick(
                        tuple(submissions),
                        scheduler_decision=attempt.scheduler_decision,
                    )
                )
                tick_result = await asyncio.shield(attempt.durable_commit_task)
            else:
                tick_result = await self._commit_tick(
                    tuple(submissions),
                    scheduler_decision=(
                        None if attempt is None else attempt.scheduler_decision
                    ),
                )
            if attempt is not None:
                return await self._complete_event_driven_attempt(attempt, tick_result)
            _LOG.debug(
                "runner_tick_committed run_id=%s tick=%s submission_count=%s",
                self._run_id.value,
                tick_value,
                len(submissions),
            )
            await self._sync_mid_run_population_entries()
            self._acknowledge_arbiter(tick_result.resolutions)
            self._maybe_crash(RunnerCrashPoint.AFTER_OBJECTIVE_COMMIT)

            if self._config.generational_run is not None:
                self._generational_boundary_stage = (
                    GenerationalBoundaryStage.OWNER_FINALIZATION_PENDING
                )
            finalized = await self._finalize_and_acknowledge(
                pendings=tuple(pendings),
                commands=tuple(commands),
                tick_result=tick_result,
            )
            await self._publish_finalized_tick(tick_result, cognitive_lod_rows)
            return await self._finish_tick_boundary(
                tick_value,
                submission_count=len(submissions),
                finalized_count=finalized,
            )
        except RunnerCrashInjected as crash:
            if attempt is not None:
                if not attempt.commit_entered:
                    await self._recover_event_driven_attempt(attempt)
                raise
            if civilization is not None:
                civilization.discard_staging()
            _LOG.warning(
                "runner_crash_injected run_id=%s tick=%s point=%s",
                self._run_id.value,
                tick_value,
                crash.point.value,
            )
            if crash.point is RunnerCrashPoint.BEFORE_OBJECTIVE_COMMIT:
                for pending in reversed(pendings):
                    try:
                        self._runtimes_by_agent(
                            pending.submission.agent_id
                        ).abort_pending(pending)
                    except AgentRuntimeError:
                        pass
                if self._pending_finalizations is not None:
                    for command in commands:
                        try:
                            await self._pending_finalizations.mark_aborted(
                                run_id=self._run_id,
                                agent_id=command.agent_id.value,
                                invocation_id=command.invocation_id,
                            )
                        except Exception:
                            _LOG.error(
                                "runner_pending_abort_failed run_id=%s "
                                "invocation_id=%s",
                                self._run_id.value,
                                command.invocation_id,
                            )
            raise
        except AgentRuntimeError:
            if attempt is not None:
                if not await self._recover_event_driven_attempt(attempt):
                    return attempt.recovery_required()
            elif civilization is not None:
                civilization.discard_staging()
            for pending in reversed(pendings):
                try:
                    self._runtimes_by_agent(pending.submission.agent_id).abort_pending(
                        pending
                    )
                except AgentRuntimeError:
                    pass
            if self._pending_finalizations is not None:
                for command in commands:
                    try:
                        await self._pending_finalizations.mark_aborted(
                            run_id=self._run_id,
                            agent_id=command.agent_id.value,
                            invocation_id=command.invocation_id,
                        )
                    except Exception:
                        _LOG.error(
                            "runner_pending_abort_failed run_id=%s invocation_id=%s",
                            self._run_id.value,
                            command.invocation_id,
                        )
            policy = self._config.cognition_failure_policy
            _LOG.error(
                "runner_cognition_failed run_id=%s tick=%s policy=%s",
                self._run_id.value,
                tick_value,
                policy.value,
            )
            if policy is CognitionFailurePolicy.ABORT_TICK:
                return RunnerAttemptReceipt(
                    tick=tick_value,
                    status=RunnerAttemptStatus.ABORTED,
                    submission_count=len(submissions),
                    finalized_count=0,
                    stop_reason=RunnerStopReasonCode.COGNITION_FAILURE,
                )
            raise
        except Exception as exc:
            if attempt is not None:
                if isinstance(exc, DurableCommitAmbiguity):
                    attempt.blocked = True
                if not await self._recover_event_driven_attempt(attempt):
                    _LOG.warning(
                        "event_driven_tick_interrupted tick=%s "
                        "reason_code=finalization_recovery_required "
                        "submission_count=%s",
                        tick_value,
                        len(submissions),
                    )
                    return attempt.recovery_required()
                _LOG.warning(
                    "event_driven_tick_aborted tick=%s reason_code=authority_failure "
                    "submission_count=%s",
                    tick_value,
                    len(submissions),
                )
                return RunnerAttemptReceipt(
                    tick=tick_value,
                    status=RunnerAttemptStatus.ABORTED,
                    submission_count=len(submissions),
                    finalized_count=0,
                    stop_reason=RunnerStopReasonCode.AUTHORITY_FAILURE,
                )
            if civilization is not None:
                civilization.discard_staging()
            for pending in reversed(pendings):
                try:
                    self._runtimes_by_agent(pending.submission.agent_id).abort_pending(
                        pending
                    )
                except AgentRuntimeError:
                    pass
            _LOG.error(
                "runner_authority_failed run_id=%s tick=%s reason=%s",
                self._run_id.value,
                tick_value,
                type(exc).__name__,
                exc_info=True,
            )
            return RunnerAttemptReceipt(
                tick=tick_value,
                status=RunnerAttemptStatus.ABORTED,
                submission_count=len(submissions),
                finalized_count=0,
                stop_reason=RunnerStopReasonCode.AUTHORITY_FAILURE,
            )
        except asyncio.CancelledError:
            if attempt is not None:
                await self._recover_event_driven_attempt(attempt)
            raise
        finally:
            if attempt is not None:
                attempt.running = False

    async def _publish_finalized_tick(
        self, result: TickResult, cognitive_lod_rows: list[CognitiveLodOwnerRow]
    ) -> None:
        tick = result.tick.value
        boundary = tick + 1
        if self._cognitive_lod_sink is not None:
            self._publish_cognitive_lod_frame(tick, cognitive_lod_rows)
        # Capture commons deltas before terminal-owner retirement.
        self._publish_commons_governance_boundary_if_complete(boundary, result=result)
        await self._retire_terminal_active_ordinals()
        if self._config.generational_run is not None:
            self._generational_boundary_stage = (
                GenerationalBoundaryStage.PUBLICATION_PENDING
            )
        self._refresh_generational_progress(result)
        self._publish_cultural_boundary_if_complete(boundary)
        await self._publish_lineage_boundary_if_complete(boundary)
        await self._publish_civilization_boundary_if_complete(boundary, result=result)

    async def _finish_tick_boundary(
        self,
        tick: int,
        *,
        submission_count: int,
        finalized_count: int,
        scheduler_decision: SchedulerTickDecision | None = None,
    ) -> RunnerAttemptReceipt:
        try:
            stop_reason = await self._evaluate_stop()
        except asyncio.CancelledError:
            if not self._config.stop_policy.allow_cancellation:
                raise
            stop_reason = RunnerStopReasonCode.CANCELLED
            if self._config.generational_run is not None:
                boundary = self._safe_boundary()
                if boundary is not None:
                    self._stop_evidence = StopEvidence(
                        boundary=boundary,
                        matched_condition_codes=(stop_reason.value,),
                        primary_condition_code=stop_reason.value,
                        criterion_evaluation_status=(
                            ExperimentCriterionEvaluationStatus.NOT_CONFIGURED
                        ),
                    )
            if self._civilization_capture is not None:
                self._civilization_capture.discard_staging()
            _LOG.info(
                "runner_cancelled_at_boundary run_id=%s tick=%s",
                self._run_id.value,
                tick,
            )
        receipt = RunnerAttemptReceipt(
            tick=tick,
            status=RunnerAttemptStatus.FINALIZED,
            submission_count=submission_count,
            finalized_count=finalized_count,
            stop_reason=stop_reason,
            scheduler_decision=scheduler_decision,
        )
        self._attempt_receipts.append(receipt)
        if stop_reason is not None:
            self._terminal_receipt = receipt
        if self._config.generational_run is not None:
            self._generational_boundary_stage = (
                GenerationalBoundaryStage.TERMINAL
                if stop_reason is not None
                else GenerationalBoundaryStage.PUBLISHED
            )
        _LOG.info(
            "runner_tick_finalized run_id=%s tick=%s submission_count=%s "
            "finalized_count=%s stop_reason=%s",
            self._run_id.value,
            tick,
            submission_count,
            finalized_count,
            "-" if stop_reason is None else stop_reason.value,
        )
        return receipt

    async def _finalize_and_acknowledge(
        self,
        *,
        pendings: tuple[PendingRuntimeFinalization, ...],
        commands: tuple[FinalizationCommand, ...],
        tick_result: TickResult | None,
        record_receipt: bool = True,
        attempt: _EventDrivenAttempt | None = None,
    ) -> int:
        finalized = 0
        for ordinal, (pending, command) in enumerate(
            zip(pendings, commands, strict=True)
        ):
            if attempt is not None and ordinal < attempt.owner_index:
                continue
            if attempt is None or not attempt.owner_finalized:
                self._maybe_crash(
                    RunnerCrashPoint.DURING_OWNER_FINALIZATION, ordinal=ordinal
                )
                runtime = self._runtimes_by_agent(pending.submission.agent_id)
                try:
                    await runtime.finalize_pending(pending)
                except (Exception, asyncio.CancelledError):
                    if attempt is not None:
                        # Native owner finalization includes fallible steps before
                        # publishing its hash. A partial transition cannot be replayed.
                        attempt.owner_finalized = runtime.is_pending_finalized(pending)
                        attempt.blocked = not attempt.owner_finalized
                    raise
                if attempt is not None:
                    attempt.owner_finalized = True
            if attempt is None or not attempt.collector_acknowledged:
                self._maybe_crash(
                    RunnerCrashPoint.BEFORE_COLLECTOR_PUBLICATION, ordinal=ordinal
                )
                assert command.delivery_id is not None
                assert command.delivery_content_hash is not None
                delivery = ObservationDelivery(
                    delivery_id=command.delivery_id,
                    content_hash=command.delivery_content_hash,
                    tick=command.tick,
                    kind="finalized_tick_owner",
                )
                ack = self._observation_sink.deliver(delivery)
                _LOG.debug(
                    "runner_delivery_ack run_id=%s tick=%s delivery_id=%s",
                    self._run_id.value,
                    command.tick,
                    ack.delivery_id,
                )
                if attempt is not None:
                    attempt.collector_acknowledged = True
                self._maybe_crash(
                    RunnerCrashPoint.AFTER_ACKNOWLEDGEMENT, ordinal=ordinal
                )
            if self._pending_finalizations is not None:
                await self._pending_finalizations.mark_finalized(
                    run_id=self._run_id,
                    agent_id=command.agent_id.value,
                    invocation_id=command.invocation_id,
                )
            finalized += 1
            if attempt is not None:
                attempt.owner_index += 1
                attempt.owner_finalized = False
                attempt.collector_acknowledged = False
            _LOG.info(
                "runner_owner_finalized run_id=%s tick=%s invocation_id=%s ordinal=%s",
                self._run_id.value,
                command.tick,
                command.invocation_id,
                ordinal,
            )
        if record_receipt and tick_result is not None:
            already = tick_result.tick.value in self._finalized_tick_ids
            if not already:
                await self._record_finalized_tick(tick_result, pendings=pendings)
            if self._ticks_committed <= tick_result.tick.value:
                self._ticks_committed = tick_result.tick.value + 1
        return finalized

    def _applied_event_driven_result(
        self, attempt: _EventDrivenAttempt
    ) -> TickResult | None:
        result = self._engine.last_tick_result
        if (
            attempt.commit_entered
            and (self._durable is None or not self._durable.fenced)
            and result is not None
            and result.tick.value == attempt.tick
            and result.base_revision.value == attempt.revision
            and result.resulting_tick.value == attempt.tick + 1
            and result.resulting_tick == self._engine.tick
            and result.resulting_revision == self._engine.revision
        ):
            return result
        return None

    async def _abort_event_driven_attempt(self, attempt: _EventDrivenAttempt) -> bool:
        """Clean up only when no objective commit can have occurred."""
        try:
            repository = self._pending_finalizations
            if repository is not None and attempt.commands:
                expected = {
                    (
                        command.agent_id.value,
                        command.invocation_id,
                    ): command.integrity_hash
                    for command in attempt.commands
                }
                for row in await repository.list_pending_for_tick(
                    run_id=self._run_id, tick=attempt.tick
                ):
                    if (
                        expected.get((row.agent_id, row.invocation_id))
                        != row.integrity_hash
                    ):
                        attempt.blocked = True
                        return False
                    await repository.mark_aborted(
                        run_id=self._run_id,
                        agent_id=row.agent_id,
                        invocation_id=row.invocation_id,
                    )
            for pending in reversed(
                attempt.pendings[: len(attempt.pendings) - attempt.owners_aborted]
            ):
                self._runtimes_by_agent(pending.submission.agent_id).abort_pending(
                    pending
                )
                attempt.owners_aborted += 1
        except Exception:
            return False
        if self._civilization_capture is not None:
            self._civilization_capture.discard_staging()
        attempt.commands.clear()
        attempt.pendings.clear()
        self._event_driven_attempt = None
        return True

    async def _recover_event_driven_attempt(self, attempt: _EventDrivenAttempt) -> bool:
        await self._settle_event_driven_commit(attempt)
        if attempt.blocked or self._applied_event_driven_result(attempt) is not None:
            return False
        if attempt.commit_entered:
            if (
                self._engine.tick.value != attempt.tick
                or self._engine.revision.value != attempt.revision
                or (self._durable is not None and self._durable.fenced)
            ):
                attempt.blocked = True
                return False
            if self._durable is not None:
                journal = self._factories.journal
                assert journal is not None
                try:
                    commit = await journal.get_tick_commit(
                        self._run_id, Tick(attempt.tick)
                    )
                except Exception:
                    attempt.blocked = True
                    return False
                if commit is not None or self._durable.fenced:
                    attempt.blocked = True
                    return False
        return await self._abort_event_driven_attempt(attempt)

    @staticmethod
    async def _settle_event_driven_commit(attempt: _EventDrivenAttempt) -> None:
        # Cancellation of the runner must not race an in-flight journal append.
        task = attempt.durable_commit_task
        if task is None:
            return
        try:
            await asyncio.shield(task)
        except DurableCommitAmbiguity:
            attempt.blocked = True
        except asyncio.CancelledError:
            if not task.cancelled():
                raise
            # A cancelled repository operation still needs journal verification.
        except Exception:
            # Compare live result and journal after the operation has settled.
            pass
        attempt.durable_commit_task = None

    def _fold_routine_attempt(
        self,
        attempt: _EventDrivenAttempt,
        owner: AgentId,
        state: RoutineOwnerState,
        observation: Observation,
    ) -> tuple[RoutineOwnerState, bool]:
        queued = attempt.routine_vetoes.pop(owner, False)
        previous = state.attempt
        if previous is None:
            return state, queued
        outcome = classify_attempt_outcome(previous, observation)
        if previous.applied is not True:
            outcome = (
                RoutineOutcomeKind.REJECTED
                if previous.applied is False
                else RoutineOutcomeKind.UNKNOWN
            )
        if outcome is RoutineOutcomeKind.UNKNOWN and not previous.routine:
            return replace(state, attempt=None), queued
        updated = record_attempt_outcome(state, previous, outcome)
        if outcome is RoutineOutcomeKind.UNKNOWN and previous.routine:
            queued = True
        return updated, queued

    def _complete_routine_attempts(
        self, attempt: _EventDrivenAttempt, result: TickResult
    ) -> None:
        rows = {row.ordinal: row for row in result.resolutions}
        for owner, (ordinal, staged) in attempt.routine_attempts.items():
            row = rows.get(ordinal)
            applied = (
                row is not None
                and row.tick.value == attempt.tick
                and row.agent_id == owner
                and row.command == staged.command
                and row.status is ActionResolutionStatus.APPLIED
            )
            state = attempt.routine_states.get(owner)
            if state is None:
                state = empty_routine_state(owner)
            attempt.routine_states[owner] = replace(
                state, attempt=replace(staged, applied=applied)
            )
        for owner, state in list(attempt.routine_states.items()):
            flag = attempt.routine_flags.get(owner)
            if flag is True:
                state = replace(
                    state,
                    consecutive_routine_invocations=(
                        state.consecutive_routine_invocations + 1
                    ),
                )
            elif flag is False:
                state = replace(state, consecutive_routine_invocations=0)
            context = attempt.routine_screened.get(owner)
            if context is not None:
                state = replace(
                    state,
                    previous_tick=attempt.tick,
                    previous_context=context,
                )
            health = attempt.routine_health.get(owner)
            if health is not None:
                state = replace(
                    state,
                    previous_health=health[0],
                    previous_unwell=health[1],
                )
            attempt.routine_states[owner] = state
        attempt.routine_attempts.clear()
        attempt.routine_completion = True

    async def _complete_event_driven_attempt(
        self, attempt: _EventDrivenAttempt, result: TickResult
    ) -> RunnerAttemptReceipt:
        if self._applied_event_driven_result(attempt) is not result:
            attempt.blocked = True
            return attempt.recovery_required()
        tick = attempt.tick
        if self._routine_enabled and not attempt.routine_completion:
            self._complete_routine_attempts(attempt, result)
        if not attempt.population_synced:
            for owner in attempt.terminal_owners:
                self._runtimes_by_agent(owner).finalize_observed_death(
                    (tick, attempt.revision)
                )
            previous_roster_size = len(self._runtimes)
            attempt.blocked = True
            await self._sync_mid_run_population_entries()
            attempt.newly_bound = tuple(
                sorted(
                    (
                        runtime.agent_id
                        for runtime in self._runtimes[previous_roster_size:]
                    ),
                    key=lambda owner: owner.value,
                )
            )
            attempt.population_synced = True
            attempt.blocked = False
            self._maybe_crash(RunnerCrashPoint.AFTER_OBJECTIVE_COMMIT)
        if not attempt.boundary_complete:
            if self._config.generational_run is not None:
                self._generational_boundary_stage = (
                    GenerationalBoundaryStage.OWNER_FINALIZATION_PENDING
                )
            await self._finalize_and_acknowledge(
                pendings=tuple(attempt.pendings),
                commands=tuple(attempt.commands),
                tick_result=result,
                record_receipt=False,
                attempt=attempt,
            )
            # The native receipt includes an asynchronous goal publication.
            # An interrupted publication has no safe retry contract.
            attempt.blocked = True
            await self._record_finalized_tick(result, pendings=tuple(attempt.pendings))
            self._ticks_committed = tick + 1
            await self._publish_finalized_tick(result, attempt.lod_rows)
            attempt.boundary_complete = True
            attempt.blocked = False
        try:
            receipt = await self._finish_tick_boundary(
                tick,
                submission_count=len(attempt.commands),
                finalized_count=attempt.owner_index,
                scheduler_decision=attempt.scheduler_decision,
            )
        except (Exception, asyncio.CancelledError):
            # An interrupted generational stop can have published externally.
            attempt.blocked = self._config.generational_run is not None
            raise
        self._event_driven_wake_states = attempt.wake_states
        self._event_driven_newly_bound = attempt.newly_bound
        if self._routine_enabled:
            roster = {runtime.agent_id for runtime in self._runtimes}
            self._routine_states = {
                owner: state
                for owner, state in attempt.routine_states.items()
                if owner in roster
            }
        self._event_driven_attempt = None
        _LOG.debug(
            "event_driven_tick_finalized tick=%s observed_live_count=%s "
            "woken_count=%s idle_count=%s wake_counts=%s",
            tick,
            len(attempt.commands) + attempt.idle_count,
            len(attempt.commands),
            attempt.idle_count,
            {reason.value: attempt.wake_counts[reason] for reason in WakeReason},
        )
        if self._routine_enabled:
            _LOG.debug(
                "routine_policies_tick_finalized tick=%s eligible_invocations=%s "
                "shortcut_count=%s rich_fallback_count=%s reason_counts=%s",
                tick,
                attempt.routine_eligible,
                attempt.routine_shortcuts,
                attempt.routine_eligible - attempt.routine_shortcuts,
                {
                    reason: attempt.routine_reasons[reason]
                    for reason in sorted(attempt.routine_reasons)
                },
            )
        return receipt

    async def recover_pending_finalizations(self) -> RunnerAttemptReceipt:
        """Complete pending subjective finalizations without rerunning cognition.

        Distinguishes pending-subjective recovery from continued execution.
        Committed objective history is never rolled back or duplicated.
        """
        self._ensure_started()
        if self._config.event_driven_cognition is not None or self._routine_enabled:
            attempt = self._event_driven_attempt
            if attempt is None:
                return RunnerAttemptReceipt(
                    tick=self._ticks_committed,
                    status=RunnerAttemptStatus.FINALIZED,
                    submission_count=0,
                    finalized_count=0,
                )
            if attempt.running or attempt.blocked:
                return attempt.recovery_required()
            attempt.running = True
            try:
                await self._settle_event_driven_commit(attempt)
                if attempt.blocked:
                    return attempt.recovery_required()
                applied = self._applied_event_driven_result(attempt)
                if applied is not None:
                    return await self._complete_event_driven_attempt(attempt, applied)
                if await self._recover_event_driven_attempt(attempt):
                    return RunnerAttemptReceipt(
                        tick=attempt.tick,
                        status=RunnerAttemptStatus.ABORTED,
                        submission_count=0,
                        finalized_count=0,
                    )
                return attempt.recovery_required()
            except RunnerCrashInjected:
                raise
            except Exception:
                return attempt.recovery_required()
            finally:
                attempt.running = False
        if self._pending_finalizations is None:
            plan = classify_resume_mode(
                run_id=self._run_id,
                ticks_committed=self._ticks_committed,
                engine_tick=self._engine.tick.value,
                pending_count=0,
                pending_tick=None,
            )
            _LOG.debug(
                "runner_recovery_noop run_id=%s mode=%s ticks_committed=%s",
                self._run_id.value,
                plan.mode.value,
                self._ticks_committed,
            )
            return RunnerAttemptReceipt(
                tick=self._ticks_committed,
                status=RunnerAttemptStatus.FINALIZED,
                submission_count=0,
                finalized_count=0,
            )

        records = await self._pending_finalizations.list_pending_for_run(
            run_id=self._run_id
        )
        plan = classify_resume_mode(
            run_id=self._run_id,
            ticks_committed=self._ticks_committed,
            engine_tick=self._engine.tick.value,
            pending_count=len(records),
            pending_tick=None if not records else records[0].tick,
        )
        _LOG.debug(
            "runner_recovery_boundary run_id=%s mode=%s pending_count=%s "
            "ticks_committed=%s engine_tick=%s",
            self._run_id.value,
            plan.mode.value,
            plan.pending_count,
            plan.ticks_committed,
            self._engine.tick.value,
        )
        if plan.mode is ResumeMode.CONTINUED_EXECUTION:
            return RunnerAttemptReceipt(
                tick=self._ticks_committed,
                status=RunnerAttemptStatus.FINALIZED,
                submission_count=0,
                finalized_count=0,
            )
        if plan.mode is ResumeMode.OBJECTIVE_REPLAY:
            _LOG.info(
                "runner_objective_replay_required run_id=%s ticks_committed=%s "
                "engine_tick=%s",
                self._run_id.value,
                self._ticks_committed,
                self._engine.tick.value,
            )
            # Objective authority already advanced; align runner cursor only.
            self._ticks_committed = self._engine.tick.value
            return RunnerAttemptReceipt(
                tick=self._ticks_committed,
                status=RunnerAttemptStatus.FINALIZED,
                submission_count=0,
                finalized_count=0,
            )

        # PENDING_SUBJECTIVE_RECOVERY
        by_tick: dict[int, list[FinalizationCommand]] = {}
        for record in records:
            command = _command_from_pending_record(record)
            by_tick.setdefault(command.tick, []).append(command)

        total_finalized = 0
        last_tick = self._ticks_committed
        for tick in sorted(by_tick):
            commands = tuple(by_tick[tick])
            pendings: list[PendingRuntimeFinalization] = []
            for command in commands:
                runtime = self._runtimes_by_agent(command.agent_id)
                pending = runtime.restore_pending_from_command(command)
                pendings.append(pending)
            # Objective already committed for this tick; synthesize receipt cursor.
            resulting_tick = Tick(tick + 1)
            if self._engine.tick.value < resulting_tick.value:
                _LOG.error(
                    "runner_recovery_corrupt run_id=%s code=objective_not_committed "
                    "tick=%s engine_tick=%s",
                    self._run_id.value,
                    tick,
                    self._engine.tick.value,
                )
                for command in commands:
                    await self._pending_finalizations.mark_aborted(
                        run_id=self._run_id,
                        agent_id=command.agent_id.value,
                        invocation_id=command.invocation_id,
                    )
                return RunnerAttemptReceipt(
                    tick=tick,
                    status=RunnerAttemptStatus.ABORTED,
                    submission_count=len(commands),
                    finalized_count=0,
                    stop_reason=RunnerStopReasonCode.AUTHORITY_FAILURE,
                )
            revision = self._engine.revision
            exact_result = self._engine.last_tick_result
            if (
                exact_result is not None
                and exact_result.tick.value == tick
                and exact_result.resulting_tick.value == resulting_tick.value
                and exact_result.resulting_revision == revision
            ):
                tick_result = exact_result
            elif self._config.generational_run is not None:
                return RunnerAttemptReceipt(
                    tick=tick,
                    status=RunnerAttemptStatus.ABORTED,
                    submission_count=len(commands),
                    finalized_count=0,
                    stop_reason=(RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED),
                )
            else:
                tick_result = TickResult(
                    tick=Tick(tick),
                    resulting_tick=resulting_tick,
                    base_revision=WorldRevision(max(0, revision.value - 1)),
                    resulting_revision=(
                        revision if revision.value > 0 else WorldRevision(0)
                    ),
                    resolutions=(),
                    events=(),
                )
                # Fix revision pairing when engine revision did not advance.
                if (
                    tick_result.resulting_revision.value
                    < tick_result.base_revision.value
                ):
                    tick_result = TickResult(
                        tick=Tick(tick),
                        resulting_tick=resulting_tick,
                        base_revision=WorldRevision(0),
                        resulting_revision=WorldRevision(0),
                        resolutions=(),
                        events=(),
                    )
                elif (
                    tick_result.resulting_revision.value
                    > tick_result.base_revision.value + 1
                ):
                    tick_result = TickResult(
                        tick=Tick(tick),
                        resulting_tick=resulting_tick,
                        base_revision=WorldRevision(revision.value),
                        resulting_revision=WorldRevision(revision.value),
                        resolutions=(),
                        events=(),
                    )
            finalized = await self._finalize_and_acknowledge(
                pendings=tuple(pendings),
                commands=commands,
                tick_result=tick_result,
            )
            await self._sync_mid_run_population_entries()
            self._publish_commons_governance_boundary_if_complete(
                tick + 1, result=tick_result
            )
            self._publish_cultural_boundary_if_complete(tick + 1)
            await self._publish_lineage_boundary_if_complete(tick + 1)
            await self._publish_civilization_boundary_if_complete(
                tick + 1, recovery=True
            )
            total_finalized += finalized
            last_tick = tick
            _LOG.info(
                "runner_pending_recovered run_id=%s tick=%s finalized_count=%s",
                self._run_id.value,
                tick,
                finalized,
            )
        last_result = self._engine.last_tick_result
        if self._config.generational_run is not None and last_result is not None:
            self._refresh_generational_progress(last_result)
        stop_reason = await self._evaluate_stop()
        receipt = RunnerAttemptReceipt(
            tick=last_tick,
            status=RunnerAttemptStatus.FINALIZED,
            submission_count=total_finalized,
            finalized_count=total_finalized,
            stop_reason=stop_reason,
        )
        self._attempt_receipts.append(receipt)
        if stop_reason is not None:
            self._terminal_receipt = receipt
        if self._config.generational_run is not None:
            self._generational_boundary_stage = (
                GenerationalBoundaryStage.TERMINAL
                if stop_reason is not None
                else GenerationalBoundaryStage.PUBLISHED
            )
        return receipt

    def set_civilization_boundary_sink(
        self, sink: CivilizationCaptureSink | None
    ) -> None:
        """Install a detached observational sink before execution or restoration."""
        if self._started or self._ticks_committed > 0:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="civilization_sink_after_start",
            )
        if self._civilization_capture is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="civilization_sink_replacement",
            )
        if sink is not None:
            if any(
                not callable(getattr(sink, name, None))
                for name in (
                    "wants_events",
                    "wants_boundary",
                    "capture_events",
                    "capture_boundary",
                )
            ):
                raise TypeError("sink must implement CivilizationCaptureSink")
            self._civilization_capture = CivilizationCaptureCoordinator(
                sink, self._run_id.value
            )
        _LOG.debug(
            "civilization_sink_installed run_id=%s installed=%s",
            self._run_id.value,
            sink is not None,
        )

    def export_civilization_capture_status(
        self,
    ) -> CivilizationRunnerCaptureStatus | None:
        capture = self._civilization_capture
        return None if capture is None else capture.status

    async def _publish_civilization_boundary_if_complete(
        self,
        boundary_tick: int,
        *,
        result: TickResult | None = None,
        recovery: bool = False,
    ) -> None:
        capture = self._civilization_capture
        if capture is None:
            return
        event_batch = None
        if recovery and boundary_tick > 0:
            journal = self._factories.journal
            if journal is not None:
                event_batch = await recover_civilization_events(
                    journal,
                    self._run_id.value,
                    boundary_tick - 1,
                )
        capture.publish(
            boundary_tick,
            self._engine.detached_objective_facts,
            result=result,
            recovery=recovery,
            event_batch=event_batch,
            owner_inventory_factory=self._export_civilization_owners,
        )

    def _export_civilization_owners(self) -> tuple[CivilizationOwnerInventory, ...]:
        generation_by_owner: dict[str, int] = {}
        for record in self._engine.lifecycle_records:
            owner = getattr(record, "agent_id", None)
            generation = getattr(record, "generation_index", None)
            if not isinstance(owner, str) or not owner:
                continue
            if isinstance(generation, bool) or not isinstance(generation, int):
                continue
            if generation < 0:
                continue
            generation_by_owner[owner] = generation
        owners = []
        for runtime in self._runtimes:
            living = runtime.status is not AgentRuntimeStatus.TERMINAL
            generation_index = generation_by_owner.get(runtime.agent_id.value, 0)
            owners.append(
                runtime.export_civilization_owner_state(
                    generation_index=generation_index,
                    living=living,
                )
            )
        return tuple(owners)

    async def _publish_initial_civilization_boundary(self) -> None:
        capture = self._civilization_capture
        if capture is None:
            return
        if capture.status.last_finalized_boundary is not None:
            return
        if not capture.wants_events():
            return
        boundary = max(self._ticks_committed, self._engine.tick.value)
        if boundary != 0:
            capture.note_missing_prefix(boundary)
            return
        if self._pending_finalizations is not None:
            try:
                records = await self._pending_finalizations.list_pending_for_run(
                    run_id=self._run_id
                )
            except Exception:
                capture.mark_failure(0, "capture_pending_check_failed")
                return
            if records:
                capture.note_missing_prefix(0)
                return
        await self._publish_civilization_boundary_if_complete(0)

    def set_commons_governance_boundary_sink(
        self, sink: CommonsGovernanceBoundarySink | None
    ) -> None:
        """Install the observational commons sink once before execution."""
        if self._started or self._ticks_committed > 0:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="commons_governance_sink_after_start",
            )
        if self._commons_governance_boundary_sink is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="commons_governance_sink_replacement",
            )
        if sink is not None and not isinstance(sink, CommonsGovernanceBoundarySink):
            raise TypeError("sink must implement CommonsGovernanceBoundarySink")
        self._commons_governance_boundary_sink = sink
        _LOG.debug(
            "commons_governance_capture_sink_installed run_id=%s active=%s",
            self._run_id.value,
            sink is not None,
        )

    def set_cognitive_lod_sink(self, sink: CognitiveLodSink | None) -> None:
        """Install the optional finalized-fidelity sink before first tick."""
        if self._config.cognitive_lod is None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="cognitive_lod_sink_requires_config",
            )
        if self._started or self._ticks_committed > 0:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="cognitive_lod_sink_after_start",
            )
        if self._cognitive_lod_sink is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="cognitive_lod_sink_replacement",
            )
        if sink is not None and not callable(getattr(sink, "publish", None)):
            raise TypeError("sink must implement publish(frame)")
        self._cognitive_lod_sink = sink
        _LOG.debug(
            "cognitive_lod_capture_sink_installed run_id=%s active=%s",
            self._run_id.value,
            sink is not None,
        )

    def cognitive_lod_coverage(self) -> CognitiveLodCoverage:
        """Return the committed and finalized extent for the collector."""
        return CognitiveLodCoverage(
            committed_through_boundary=self._engine.tick.value,
            finalized_through_boundary=self._ticks_committed,
        )

    @property
    def cognitive_lod_capture_fault(self) -> tuple[str, int] | None:
        if self._cognitive_lod_capture_fault_code is None:
            return None
        return (
            self._cognitive_lod_capture_fault_code,
            self._cognitive_lod_capture_fault_tick or 0,
        )

    def _fail_cognitive_lod_capture(self, code: str, tick: int) -> None:
        if self._cognitive_lod_capture_fault_code is not None:
            return
        self._cognitive_lod_capture_fault_code = code
        self._cognitive_lod_capture_fault_tick = tick
        self._cognitive_lod_sink = None
        _LOG.warning(
            "cognitive_lod_capture_failed run_id=%s tick=%s reason_code=%s",
            self._run_id.value,
            tick,
            code,
        )

    def _publish_cognitive_lod_frame(
        self, observation_tick: int, rows: list[CognitiveLodOwnerRow]
    ) -> None:
        sink = self._cognitive_lod_sink
        if sink is None:
            return
        if len(rows) > MAX_COGNITIVE_LOD_REPORT_OWNER_ROWS:
            self._fail_cognitive_lod_capture("capture_quota_exceeded", observation_tick)
            return
        try:
            ordered = tuple(sorted(rows, key=lambda row: row.agent_id.value))
            frame = CognitiveLodFinalizedTick(
                observation_tick=observation_tick,
                resulting_tick=observation_tick + 1,
                owners=ordered,
            )
            if len(frame.owners) != len(rows):
                self._fail_cognitive_lod_capture("capture_mismatch", observation_tick)
                return
            sink.publish(frame)
        except CognitiveLodCaptureQuotaExceeded:
            self._fail_cognitive_lod_capture("capture_quota_exceeded", observation_tick)
        except (TypeError, ValueError):
            self._fail_cognitive_lod_capture("capture_mismatch", observation_tick)
        except Exception:
            self._fail_cognitive_lod_capture("capture_sink_failed", observation_tick)

    def export_commons_governance_capture_status(
        self,
    ) -> CommonsGovernanceRunnerCaptureStatus | None:
        """Return runner-owned commons capture health when a sink is installed."""
        if self._commons_governance_boundary_sink is None:
            return None
        if self._commons_governance_capture_failed:
            return CommonsGovernanceRunnerCaptureStatus.UNAVAILABLE
        if self._commons_governance_capture_last_boundary is None:
            return CommonsGovernanceRunnerCaptureStatus.UNAVAILABLE
        return CommonsGovernanceRunnerCaptureStatus.COMPLETE

    def _mark_commons_governance_capture_failure(
        self, boundary_tick: int, code: str
    ) -> None:
        if self._commons_governance_capture_failed:
            return
        self._commons_governance_capture_failed = True
        self._commons_governance_capture_failure_boundary = boundary_tick
        self._commons_governance_capture_failure_code = code
        _LOG.warning(
            "commons_governance_capture_failed run_id=%s boundary_tick=%s "
            "reason_code=%s",
            self._run_id.value,
            boundary_tick,
            code,
        )

    def _build_commons_governance_owner_deltas(
        self, *, committed_tick: int | None
    ) -> tuple[CommonsGovernanceOwnerDelta, ...]:
        from agents.cognition.commons_governance import (
            CommonsEvidenceCode,
            CommonsLedger,
            proposal_is_contested,
            proposal_is_supported,
        )
        from world.models import LifeStatus
        from world.values import round_physical

        body_by_entity = {
            body.entity_id: body for body in self._engine.detached_bodies()
        }
        entity_by_agent = {
            registration.agent_id: registration.entity_id
            for registration in self._engine.ordered_registrations
        }
        owners: list[CommonsGovernanceOwnerDelta] = []
        for runtime in self._runtimes:
            living = runtime.status is not AgentRuntimeStatus.TERMINAL
            thirst_tenths: int | None = None
            entity_id = entity_by_agent.get(runtime.agent_id)
            body = None if entity_id is None else body_by_entity.get(entity_id)
            if body is not None:
                living = body.life_status is LifeStatus.ALIVE
                thirst_tenths = round(round_physical(body.thirst.value) * 10.0)
            transitions: list[CommonsGovernanceTransitionDelta] = []
            considerations: list[CommonsGovernanceConsiderationDelta] = []
            proposals: list[CommonsGovernanceProposalHead] = []
            ledger = runtime._loop.commons_governance_ledger_if_present()
            if type(ledger) is CommonsLedger:
                for transition in ledger.transitions:
                    if (
                        committed_tick is not None
                        and transition.source_tick != committed_tick
                    ):
                        continue
                    transitions.append(
                        CommonsGovernanceTransitionDelta(
                            owner_id=transition.owner_id,
                            stock_id=transition.stock_id,
                            source_tick=transition.source_tick,
                            code=transition.code.value
                            if type(transition.code) is CommonsEvidenceCode
                            else str(transition.code),
                            transition_id=transition.transition_id,
                            quantity_tenths=transition.quantity_tenths,
                            signal=(
                                None
                                if transition.signal is None
                                else transition.signal.value
                            ),
                            proposal_id=transition.proposal_id,
                            actor_id=transition.actor_id,
                            stance=(
                                None
                                if transition.stance is None
                                else transition.stance.value
                            ),
                            reported_tick=transition.reported_tick,
                            occurrence_ref=transition.occurrence_ref,
                        )
                    )
                for consideration in ledger.considerations:
                    if (
                        committed_tick is not None
                        and consideration.tick != committed_tick
                    ):
                        continue
                    considerations.append(
                        CommonsGovernanceConsiderationDelta(
                            owner_id=consideration.owner_id,
                            tick=consideration.tick,
                            target_id=consideration.target_id,
                            opportunity=consideration.opportunity.value,
                            choice=consideration.choice.value,
                            proposal_id=consideration.proposal_id,
                        )
                    )
                for stock in ledger.stocks:
                    for proposal in stock.proposals:
                        support_count = sum(
                            1
                            for contributor in proposal.contributors
                            if contributor.stance is not None
                            and contributor.stance.value == "support"
                        )
                        oppose_count = sum(
                            1
                            for contributor in proposal.contributors
                            if contributor.stance is not None
                            and contributor.stance.value == "oppose"
                        )
                        criticism_count = sum(
                            1
                            for contributor in proposal.contributors
                            if contributor.criticize_tick is not None
                        )
                        monitor_checks = sum(
                            1
                            for transition in ledger.transitions
                            if transition.stock_id == stock.stock_id
                            and transition.code is CommonsEvidenceCode.STOCK_CHECKED
                            and (
                                committed_tick is None
                                or transition.source_tick == committed_tick
                            )
                        )
                        recipients: list[EntityId] = []
                        if proposal.peer_id is not None:
                            recipients.append(proposal.peer_id)
                        for contributor in proposal.contributors:
                            if contributor.speaker_id not in recipients:
                                recipients.append(contributor.speaker_id)
                        recipients.sort(key=lambda item: item.value)
                        absolute = (
                            committed_tick
                            if committed_tick is not None
                            else max(0, ledger.last_processed_tick)
                        )
                        proposals.append(
                            CommonsGovernanceProposalHead(
                                owner_id=ledger.owner_id,
                                stock_id=stock.stock_id,
                                proposal_id=proposal.proposal_id,
                                topic=proposal.topic,
                                proposer_id=proposal.proposer_id,
                                peer_id=proposal.peer_id,
                                origin_tick=proposal.origin_tick,
                                supported=proposal_is_supported(proposal),
                                opposed=oppose_count > 0,
                                contested=proposal_is_contested(
                                    proposal, stock, absolute
                                ),
                                support_count=support_count,
                                oppose_count=oppose_count,
                                access_claim_count=len(proposal.access_claims)
                                + len(stock.access_claims),
                                criticism_count=criticism_count,
                                monitor_check_count=monitor_checks,
                                eligible_recipient_ids=tuple(recipients),
                            )
                        )
            owners.append(
                CommonsGovernanceOwnerDelta(
                    owner_id=runtime.agent_id,
                    living=living,
                    transitions=tuple(transitions),
                    considerations=tuple(considerations),
                    proposals=tuple(proposals),
                    thirst_tenths=thirst_tenths,
                )
            )
        owners.sort(key=lambda item: item.owner_id.value)
        return tuple(owners)

    def _publish_commons_governance_boundary_if_complete(
        self,
        boundary_tick: int,
        *,
        result: TickResult | None = None,
    ) -> None:
        sink = self._commons_governance_boundary_sink
        if sink is None or self._commons_governance_capture_failed:
            return
        if (
            self._commons_governance_capture_last_boundary is not None
            and boundary_tick <= self._commons_governance_capture_last_boundary
        ):
            return
        try:
            committed_tick = None if boundary_tick == 0 else boundary_tick - 1
            owners = self._build_commons_governance_owner_deltas(
                committed_tick=committed_tick
            )
            frame = boundary_from_tick_result(
                run_id=self._run_id.value,
                boundary_tick=boundary_tick,
                result=result,
                owners=owners,
            )
        except Exception:
            self._mark_commons_governance_capture_failure(
                boundary_tick, "capture_build_failed"
            )
            return
        try:
            sink.capture(frame)
        except Exception:
            self._mark_commons_governance_capture_failure(
                boundary_tick, "capture_failed"
            )
            return
        self._commons_governance_capture_last_boundary = boundary_tick
        _LOG.debug(
            "commons_governance_boundary_published run_id=%s boundary_tick=%s "
            "owner_count=%s",
            self._run_id.value,
            boundary_tick,
            len(frame.owners),
        )

    def _publish_initial_commons_governance_boundary(self) -> None:
        if self._commons_governance_boundary_sink is None:
            return
        if self._commons_governance_capture_last_boundary is not None:
            return
        if self._ticks_committed != 0:
            return
        self._publish_commons_governance_boundary_if_complete(0)

    def set_cultural_boundary_sink(self, sink: CulturalBoundarySink | None) -> None:
        """Install the observational sink once before execution or restore."""
        if self._started or self._ticks_committed > 0:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="cultural_sink_after_start",
            )
        if self._cultural_boundary_sink is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="cultural_sink_replacement",
            )
        if sink is not None and not isinstance(sink, CulturalBoundarySink):
            raise TypeError("sink must implement CulturalBoundarySink")
        self._cultural_boundary_sink = sink
        _LOG.debug(
            "cultural_capture_sink_installed run_id=%s active=%s",
            self._run_id.value,
            sink is not None,
        )

    def export_cultural_capture_status(self) -> CulturalCaptureStatus:
        """Return runner-owned capture health even after exporter failure."""
        return CulturalCaptureStatus(
            active=(
                self._cultural_boundary_sink is not None
                and not self._cultural_capture_failed
            ),
            failed=self._cultural_capture_failed,
            failure_boundary=self._cultural_capture_failure_boundary,
            failure_code=self._cultural_capture_failure_code,
            missing_prefix_through=self._cultural_missing_prefix_through,
        )

    async def export_observer_culture_boundary(self) -> object:
        """Export one bounded, metadata-only culture source boundary.

        This is a trusted experiment seam. It reads narrow owner ledgers and the
        detached physical roster; it never exports fork state, memories,
        prompts, commands, or events, and it never advances a tick.
        """

        from simulation.observer_culture_source import build_observer_culture_source

        await self._assert_finalized_boundary_ready(allow_terminal=True)
        boundary_tick = self._ticks_committed
        state_revision = self._engine.revision.value
        unavailable: list[str] = []
        cultural = None
        try:
            cultural = self._build_cultural_boundary(boundary_tick)
        except Exception:
            unavailable.extend(
                (
                    "technology_diffusion",
                    "cultural_narratives",
                    "vocabulary",
                )
            )
            _LOG.warning(
                "observer_culture_source_unavailable run_id=%s boundary=%s "
                "source=cultural reason=capture_failed",
                self._run_id.value,
                boundary_tick,
            )
        ledgers: dict[str, tuple[object, ...]] = {}
        for source_name, export in (
            ("scientific_models", self.export_scientific_model_ledgers),
            ("social_norms", self.export_social_norm_ledgers),
            ("social_conventions", self.export_social_convention_ledgers),
            ("formal_rules", self.export_formal_rule_ledgers),
        ):
            try:
                ledgers[source_name] = tuple(export())
            except Exception:
                ledgers[source_name] = ()
                unavailable.append(source_name)
                _LOG.warning(
                    "observer_culture_source_unavailable run_id=%s boundary=%s "
                    "source=%s reason=capture_failed",
                    self._run_id.value,
                    boundary_tick,
                    source_name,
                )
        source = build_observer_culture_source(
            run_id=self._run_id.value,
            boundary_tick=boundary_tick,
            state_revision=state_revision,
            cultural=cultural,
            scientific_models=ledgers["scientific_models"],
            social_norms=ledgers["social_norms"],
            social_conventions=ledgers["social_conventions"],
            formal_rules=ledgers["formal_rules"],
            registrations=tuple(self._engine.ordered_registrations),
            bodies=tuple(self._engine.detached_bodies()),
            unavailable=tuple(sorted(set(unavailable))),
        )
        _LOG.info(
            "observer_culture_boundary_exported run_id=%s boundary=%s "
            "owners=%s unavailable_sources=%s",
            self._run_id.value,
            boundary_tick,
            len(source.placements),
            len(set(unavailable)),
        )
        return source

    def _mark_cultural_capture_failure(self, boundary_tick: int, code: str) -> None:
        if self._cultural_capture_failed:
            return
        self._cultural_capture_failed = True
        self._cultural_capture_failure_boundary = boundary_tick
        self._cultural_capture_failure_code = code
        _LOG.warning(
            "cultural_capture_failed run_id=%s boundary_tick=%s reason_code=%s",
            self._run_id.value,
            boundary_tick,
            code,
        )

    def _build_cultural_boundary(self, boundary_tick: int) -> CulturalBoundaryExport:
        generation_by_owner: dict[str, int] = {}
        for record in self._engine.lifecycle_records:
            owner = getattr(record, "agent_id", None)
            generation = getattr(record, "generation_index", None)
            if not isinstance(owner, str) or not owner:
                continue
            if isinstance(generation, bool) or not isinstance(generation, int):
                continue
            if generation < 0:
                continue
            generation_by_owner[owner] = generation
        owners = []
        for runtime in self._runtimes:
            living = runtime.status is not AgentRuntimeStatus.TERMINAL
            generation_index = generation_by_owner.get(runtime.agent_id.value, 0)
            owners.append(
                runtime.export_cultural_owner_state(
                    generation_index=generation_index,
                    living=living,
                )
            )
        return CulturalBoundaryExport(
            run_id=self._run_id.value,
            boundary_tick=boundary_tick,
            owners=tuple(owners),
        )

    def _publish_cultural_boundary_if_complete(self, boundary_tick: int) -> None:
        sink = self._cultural_boundary_sink
        if sink is None or self._cultural_capture_failed:
            return
        if (
            self._cultural_capture_last_boundary is not None
            and boundary_tick <= self._cultural_capture_last_boundary
        ):
            return
        try:
            frame = self._build_cultural_boundary(boundary_tick)
        except Exception:
            self._mark_cultural_capture_failure(boundary_tick, "capture_build_failed")
            return
        try:
            sink.capture(frame)
        except Exception:
            self._mark_cultural_capture_failure(boundary_tick, "capture_failed")
            return
        self._cultural_capture_last_boundary = boundary_tick
        _LOG.debug(
            "cultural_boundary_published run_id=%s boundary_tick=%s owner_count=%s",
            self._run_id.value,
            boundary_tick,
            len(frame.owners),
        )

    async def _publish_initial_cultural_boundary(self) -> None:
        if self._cultural_boundary_sink is None:
            return
        if self._cultural_capture_last_boundary is not None:
            return
        if self._ticks_committed != 0:
            self._cultural_missing_prefix_through = self._ticks_committed
            return
        if self._pending_finalizations is not None:
            try:
                records = await self._pending_finalizations.list_pending_for_run(
                    run_id=self._run_id
                )
            except Exception:
                self._mark_cultural_capture_failure(0, "capture_pending_check_failed")
                return
            if records:
                self._cultural_missing_prefix_through = 0
                _LOG.warning(
                    "cultural_capture_initial_pending run_id=%s boundary_tick=%s "
                    "reason_code=%s",
                    self._run_id.value,
                    0,
                    "capture_missing_prefix",
                )
                return
        self._publish_cultural_boundary_if_complete(0)

    def set_lineage_boundary_sink(self, sink: object | None) -> None:
        """Install the observational lineage sink before execution or restore."""
        if self._started or self._ticks_committed > 0:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="lineage_sink_after_start",
            )
        if self._lineage_boundary_sink is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="lineage_sink_replacement",
            )
        if sink is not None and not callable(getattr(sink, "capture", None)):
            raise TypeError("sink must implement LineageBoundarySink")
        self._lineage_boundary_sink = sink
        _LOG.debug(
            "lineage_capture_sink_installed run_id=%s active=%s",
            self._run_id.value,
            sink is not None,
        )

    def _mark_lineage_capture_failure(self, boundary_tick: int, code: str) -> None:
        if self._lineage_capture_failed:
            return
        self._lineage_capture_failed = True
        self._lineage_capture_failure_boundary = boundary_tick
        self._lineage_capture_failure_code = code
        _LOG.warning(
            "lineage_capture_failed run_id=%s boundary_tick=%s reason_code=%s",
            self._run_id.value,
            boundary_tick,
            code,
        )

    async def _publish_lineage_boundary_if_complete(self, boundary_tick: int) -> None:
        sink = self._lineage_boundary_sink
        if sink is None or self._lineage_capture_failed:
            return
        if (
            self._lineage_capture_last_boundary is not None
            and boundary_tick <= self._lineage_capture_last_boundary
        ):
            return
        try:
            frames = self._build_lineage_frames(boundary_tick)
        except Exception:
            self._mark_lineage_capture_failure(boundary_tick, "capture_build_failed")
            return
        try:
            for frame in frames:
                await sink.capture(frame)  # type: ignore[attr-defined]
        except Exception:
            self._mark_lineage_capture_failure(boundary_tick, "capture_failed")
            return
        self._lineage_capture_last_boundary = boundary_tick
        _LOG.debug(
            "lineage_boundary_published run_id=%s boundary_tick=%s scope_count=%s",
            self._run_id.value,
            boundary_tick,
            len(frames),
        )

    async def _publish_initial_lineage_boundary(self) -> None:
        if self._lineage_boundary_sink is None or self._lineage_capture_failed:
            return
        if self._lineage_capture_last_boundary is not None:
            return
        if self._ticks_committed != 0:
            return
        if self._pending_finalizations is not None:
            try:
                records = await self._pending_finalizations.list_pending_for_run(
                    run_id=self._run_id
                )
            except Exception:
                self._mark_lineage_capture_failure(0, "capture_pending_check_failed")
                return
            if records:
                return
        await self._publish_lineage_boundary_if_complete(0)

    def _build_lineage_frames(self, boundary_tick: int) -> tuple[object, ...]:
        from simulation.lineage_identity import (
            LineageEvidenceClass,
            LineageFamily,
        )
        from simulation.lineage_models import (
            LineageCoverage,
            LineageCoverageState,
            LineageScope,
        )
        from simulation.lineage_objective import (
            extract_agent_lifecycle_facts,
            extract_kinship_source_edges,
            extract_record_source_artifacts,
            project_genealogy_lineage,
            project_record_lineage,
        )
        from simulation.lineage_ports import LineageBoundaryFrame
        from simulation.lineage_subjective import (
            extract_owner_lineage_source,
            project_owner_lineage,
        )

        frames: list[object] = []
        coverage = LineageCoverage(
            state=LineageCoverageState.COMPLETE,
            capture_start_tick=0,
            capture_end_tick=boundary_tick,
            policy_version="lineage-capture.v1",
        )

        genealogy_scope = LineageScope(
            run_id=self._run_id,
            family=LineageFamily.GENEALOGY,
            evidence_class=LineageEvidenceClass.OBJECTIVE,
        )
        if self._engine.kinship_channel_active:
            objective_projection = self._engine.detached_objective_projection()
            registrations = self._engine.ordered_registrations
            body_status = {
                body.entity_id: body.life_status for body in objective_projection.bodies
            }
            entry_ticks: dict[str, int] = {}
            for record in self._engine.lifecycle_records:
                record_agent = getattr(record, "agent_id", None)
                record_entry = getattr(record, "entry_tick", None)
                if isinstance(record_agent, str) and isinstance(record_entry, int):
                    entry_ticks[record_agent] = record_entry
            facts = extract_agent_lifecycle_facts(
                bodies=tuple(
                    (
                        registration.agent_id.value,
                        registration.entity_id.value,
                        body_status[registration.entity_id],
                    )
                    for registration in registrations
                    if registration.entity_id in body_status
                ),
                lifecycle_entry_ticks=entry_ticks,
                observed_tick=boundary_tick,
            )
            from world.kinship import KinshipGraph

            kinship_graph = self._engine.kinship_graph
            if type(kinship_graph) is not KinshipGraph:
                return ()
            genealogy = project_genealogy_lineage(
                run_id=self._run_id,
                boundary_tick=boundary_tick,
                source_edges=extract_kinship_source_edges(kinship_graph),
                lifecycle_facts=facts,
                coverage=coverage,
            )
            if genealogy.nodes or genealogy.edges:
                frames.append(
                    LineageBoundaryFrame(
                        run_id=self._run_id,
                        scope=genealogy_scope,
                        boundary_tick=boundary_tick,
                        observed_boundary=boundary_tick,
                        nodes=genealogy.nodes,
                        edges=genealogy.edges,
                        coverage=coverage,
                        source_revision="objective-v1",
                    )
                )

        record_scope = LineageScope(
            run_id=self._run_id,
            family=LineageFamily.RECORD,
            evidence_class=LineageEvidenceClass.OBJECTIVE,
        )
        try:
            sample = engine_snapshot(
                self._engine,
                snapshot_id=SnapshotId(f"lineage-{self._run_id.value}-{boundary_tick}"),
                next_tick=Tick(boundary_tick),
            )
            artifacts = extract_record_source_artifacts(
                sample.artifacts, observed_tick=boundary_tick
            )
        except Exception:
            artifacts = ()
        if artifacts:
            records = project_record_lineage(
                run_id=self._run_id,
                boundary_tick=boundary_tick,
                artifacts=artifacts,
                events=(),
                coverage=coverage,
            )
            frames.append(
                LineageBoundaryFrame(
                    run_id=self._run_id,
                    scope=record_scope,
                    boundary_tick=boundary_tick,
                    observed_boundary=boundary_tick,
                    nodes=records.nodes,
                    edges=records.edges,
                    coverage=coverage,
                    source_revision="objective-v1",
                )
            )

        families = (
            LineageFamily.MENTORSHIP,
            LineageFamily.KNOWLEDGE,
            LineageFamily.TECHNOLOGY,
            LineageFamily.NARRATIVE,
            LineageFamily.OFFICE_SUCCESSION,
        )
        for runtime in self._runtimes:
            checkpoint = runtime.export_lineage_owner_state()
            source = extract_owner_lineage_source(
                checkpoint, run_id=self._run_id, boundary_tick=boundary_tick
            )
            for family in families:
                owner_projection = project_owner_lineage(source, family, boundary_tick)
                if not owner_projection.nodes and not owner_projection.edges:
                    continue
                frames.append(
                    LineageBoundaryFrame(
                        run_id=self._run_id,
                        scope=LineageScope(
                            run_id=self._run_id,
                            family=family,
                            evidence_class=LineageEvidenceClass.SUBJECTIVE,
                            owner_id=runtime.agent_id.value,
                        ),
                        boundary_tick=boundary_tick,
                        observed_boundary=boundary_tick,
                        nodes=owner_projection.nodes,
                        edges=owner_projection.edges,
                        coverage=owner_projection.coverage,
                        source_revision="owner-checkpoint-v1",
                    )
                )
        return tuple(frames)

    async def initialize_finalized_boundary(self) -> None:
        """Start runtimes and publish boundary zero without advancing a tick."""
        if self._closed:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG, stage="closed"
            )
        if self._terminal_receipt is not None or self._finished_result is not None:
            raise ForkCheckpointError(
                "fork_terminal_boundary", "runner is already terminal"
            )
        if self._ticks_committed != 0 or self._engine.tick.value != 0:
            raise ForkCheckpointError(
                "fork_boundary_not_finalized", "initialization requires boundary zero"
            )
        if not self._started:
            for runtime in self._runtimes:
                if runtime.status is AgentRuntimeStatus.CREATED:
                    runtime.start()
                elif runtime.status is not AgentRuntimeStatus.ACTIVE:
                    raise ForkCheckpointError(
                        "fork_boundary_not_finalized", "runtime is not active"
                    )
            self._started = True
        await self._publish_initial_cultural_boundary()
        self._publish_initial_commons_governance_boundary()
        await self._publish_initial_lineage_boundary()
        await self._publish_initial_civilization_boundary()
        _LOG.info(
            "runner_finalized_boundary_initialized run_id=%s owner_count=%s",
            self._run_id.value,
            len(self._runtimes),
        )

    async def _assert_finalized_boundary_ready(
        self, *, allow_terminal: bool = False
    ) -> None:
        """Shared finalized-boundary guards for fork and research exports."""

        if self._event_driven_attempt is not None:
            raise ForkCheckpointError(
                "fork_boundary_not_finalized", "event-driven tick is incomplete"
            )
        if not self._started:
            raise ForkCheckpointError(
                "fork_boundary_not_finalized", "runner is not initialized"
            )
        if not allow_terminal and (
            self._terminal_receipt is not None or self._finished_result is not None
        ):
            raise ForkCheckpointError(
                "fork_terminal_boundary", "runner is already terminal"
            )
        if self._ticks_committed != self._engine.tick.value:
            raise ForkCheckpointError(
                "fork_boundary_not_finalized", "runner and engine ticks disagree"
            )
        if (
            self._config.generational_run is not None
            and self._generational_boundary_stage is GenerationalBoundaryStage.TERMINAL
            and not allow_terminal
        ):
            raise ForkCheckpointError(
                "fork_terminal_boundary", "generational stage is terminal"
            )
        if self._pending_finalizations is not None:
            records = await self._pending_finalizations.list_pending_for_run(
                run_id=self._run_id
            )
            if records:
                raise ForkCheckpointError(
                    "fork_boundary_not_finalized", "pending finalizations exist"
                )
        if allow_terminal:
            if self._terminal_receipt is not None and self._finished_result is None:
                raise ForkCheckpointError(
                    "research_boundary_incomplete",
                    "terminal receipt without a finished result",
                )
            if (
                self._finished_result is not None
                and self._finished_result.ticks_committed != self._ticks_committed
            ):
                raise ForkCheckpointError(
                    "research_boundary_incomplete",
                    "finished result disagrees with runner cursors",
                )
            if (
                self._config.generational_run is not None
                and self._generational_boundary_stage
                in {
                    GenerationalBoundaryStage.OWNER_FINALIZATION_PENDING,
                    GenerationalBoundaryStage.PUBLICATION_PENDING,
                }
            ):
                raise ForkCheckpointError(
                    "research_boundary_incomplete",
                    "owner finalization or publication is pending",
                )
        elif (
            self._cultural_boundary_sink is not None
            and not self._cultural_capture_failed
            and self._cultural_capture_last_boundary != self._ticks_committed
        ):
            raise ForkCheckpointError(
                "fork_boundary_not_finalized", "cultural baseline is not published"
            )

    async def _detached_boundary_inputs(
        self, *, allow_terminal: bool = False
    ) -> _DetachedBoundaryInputs:
        """Assemble detached boundary inputs without capturing a fork checkpoint.

        ``allow_terminal=False`` preserves every strict fork guard. Terminal
        research inspection still requires agreed cursors and complete owner
        finalization/publication; it never weakens fork eligibility.
        """
        await self._assert_finalized_boundary_ready(allow_terminal=allow_terminal)
        runtime_states = tuple(
            runtime.export_fork_state() for runtime in self._runtimes
        )
        owner_states = []
        for bundle in self._agents:
            record = bundle.runtime.retired_record
            if record is not None:
                assert type(record) is RetiredOwnerRecord
                owner_states.append(record.subjective_state)
                continue
            if not isinstance(bundle.bundle, ForkCapableSubjectiveOwnerBundle):
                raise ForkCheckpointError(
                    "fork_state_unsupported", "owner bundle is not fork capable"
                )
            owner_states.append(await bundle.bundle.export_fork_state())
        registrations = self._engine.ordered_registrations
        runtime_ids = {state.checkpoint.agent_id for state in runtime_states}
        owner_ids = {state.scope.owner_id for state in owner_states}
        registration_ids = {item.agent_id for item in registrations}
        if (
            runtime_ids != registration_ids
            or owner_ids != registration_ids
            or len(runtime_ids) != len(registrations)
        ):
            raise ForkCheckpointError(
                "fork_roster_mismatch", "captured roster is incomplete"
            )
        boundary_tick = Tick(self._ticks_committed)
        snapshot = engine_snapshot(
            self._engine,
            snapshot_id=SnapshotId(
                f"fork-{self._run_id.value}-t{self._ticks_committed}"
            ),
            next_tick=boundary_tick,
        )
        return _DetachedBoundaryInputs(
            boundary_tick=boundary_tick,
            boundary_revision=self._engine.revision,
            config_fingerprint=runner_config_fingerprint(self._config),
            registrations=tuple(registrations),
            runtime_states=runtime_states,
            owner_states=tuple(owner_states),
            snapshot=snapshot,
        )

    async def capture_fork_checkpoint(self) -> RunnerForkCheckpoint:
        """Capture complete process-local state at a finalized boundary."""
        inputs = await self._detached_boundary_inputs(allow_terminal=False)
        checkpoint = RunnerForkCheckpoint(
            run_id=self._run_id,
            config=self._config,
            config_fingerprint=inputs.config_fingerprint,
            boundary_tick=inputs.boundary_tick,
            boundary_revision=inputs.boundary_revision,
            snapshot=inputs.snapshot,
            bootstrap=self._bootstrap,
            bootstrap_snapshot=self._bootstrap_checkpoint,
            registrations=inputs.registrations,
            runtime_states=inputs.runtime_states,
            owner_states=inputs.owner_states,
            runner_control=self.export_runtime_checkpoint(),
        )
        _LOG.info(
            "runner_fork_checkpoint_captured run_id=%s boundary_tick=%s owner_count=%s",
            self._run_id.value,
            self._ticks_committed,
            len(inputs.registrations),
        )
        return checkpoint

    async def export_finalized_research_boundary(self) -> object:
        """Export the public scientific projection of this finalized boundary.

        This is a detached inspection artifact. Calling it never advances a
        tick, mutates a ledger, or feeds data back into cognition.
        """
        from simulation.fork_checkpoint import (
            FinalizedResearchBoundary,
            FinalizedResearchOwnerSnapshot,
            ResearchResourceHolding,
        )

        inputs = await self._detached_boundary_inputs(allow_terminal=True)
        generations: dict[str, int] = {}
        for record in self._engine.lifecycle_records:
            owner = getattr(record, "agent_id", None)
            generation = getattr(record, "generation_index", None)
            if not isinstance(owner, str) or not owner:
                continue
            if isinstance(generation, bool) or not isinstance(generation, int):
                continue
            if generation < 0:
                continue
            generations[owner] = generation
        living_by_owner = {
            runtime.agent_id.value: runtime.status is not AgentRuntimeStatus.TERMINAL
            for runtime in self._runtimes
        }
        runtime_by_agent = {
            state.checkpoint.agent_id: state for state in inputs.runtime_states
        }
        live_runtime_by_agent = {
            runtime.agent_id: runtime for runtime in self._runtimes
        }
        entity_by_agent = {
            registration.agent_id: registration.entity_id
            for registration in inputs.registrations
        }
        owners: list[FinalizedResearchOwnerSnapshot] = []
        for registration in inputs.registrations:
            owner_state = inputs.owner_state(registration.agent_id)
            runtime_state = runtime_by_agent[registration.agent_id]
            runtime_checkpoint = runtime_state.checkpoint
            owners.append(
                FinalizedResearchOwnerSnapshot(
                    owner_id=registration.agent_id,
                    entity_id=registration.entity_id,
                    generation_index=generations.get(registration.agent_id.value, 0),
                    living=living_by_owner.get(registration.agent_id.value, False),
                    memories=tuple(owner_state.memory.traces),
                    memory_reconstructions=tuple(owner_state.memory.reconstructions),
                    memory_access_operations=tuple(
                        owner_state.memory.access_operations
                    ),
                    beliefs=tuple(owner_state.belief.beliefs),
                    belief_histories=tuple(owner_state.belief.histories),
                    relationship_profiles=tuple(owner_state.relationship.profiles),
                    relationship_histories=tuple(owner_state.relationship.histories),
                    norm_ledger=runtime_checkpoint.social_norms,
                    institution_concept_ledger=(
                        runtime_checkpoint.institution_concepts
                    ),
                    practical_knowledge_ledger=(runtime_checkpoint.practical_knowledge),
                    narrative_ledger=runtime_checkpoint.cultural_narratives,
                    cultural_owner=live_runtime_by_agent[
                        registration.agent_id
                    ].export_cultural_owner_state(
                        generation_index=generations.get(
                            registration.agent_id.value, 0
                        ),
                        living=living_by_owner.get(registration.agent_id.value, False),
                    ),
                    runtime_checkpoint=runtime_checkpoint,
                )
            )
        events = tuple(
            event
            for event in self._engine.export_events().events
            if event.tick < inputs.boundary_tick.value
        )
        item_counts: dict[str, int] = {
            agent_id.value: 0 for agent_id in entity_by_agent
        }
        entity_to_agent = {
            entity.value: agent.value for agent, entity in entity_by_agent.items()
        }
        for item in inputs.snapshot.items:
            holder = getattr(item, "holder_id", None)
            if holder is None:
                continue
            agent_id = entity_to_agent.get(holder.value)
            if agent_id is None:
                continue
            item_counts[agent_id] += 1
        holdings = tuple(
            ResearchResourceHolding(
                agent_id=agent_id,
                item_count=float(count),
            )
            for agent_id, count in sorted(item_counts.items())
        )
        population = self._generational_progress
        if population is None and self._config.generational_run is not None:
            population = build_population_progress(
                lifecycle_records=self._engine.lifecycle_records,
                detached_bodies=self._engine.detached_bodies(),
                boundary_tick=self._ticks_committed,
            )
        boundary = FinalizedResearchBoundary(
            run_id=self._run_id,
            boundary_tick=inputs.boundary_tick,
            boundary_revision=inputs.boundary_revision,
            config_fingerprint=inputs.config_fingerprint,
            owners=tuple(owners),
            events=events,
            resource_holdings=holdings,
            population_progress=population,
        )
        _LOG.info(
            "runner_finalized_research_boundary_exported run_id=%s "
            "boundary_tick=%s owner_count=%s event_count=%s",
            self._run_id.value,
            inputs.boundary_tick.value,
            len(owners),
            len(events),
        )
        return boundary

    async def export_resilience_boundary(self) -> object:
        """Export a narrow resilience witness at a finalized boundary.

        Inspect-only: never advances ticks, installs sinks, or returns a
        ``WorldSnapshot`` / raw ledger.
        """

        from simulation.resilience_evidence import (
            MAX_RESILIENCE_FRAME_ROWS,
            MAX_RESILIENCE_INFRASTRUCTURE_ASSETS,
            MAX_RESILIENCE_MANAGED_STOCKS,
            MAX_RESILIENCE_ROSTER,
            OwnerLaneState,
            ResilienceBodyRow,
            ResilienceBoundaryFacts,
            ResilienceEvidenceError,
            ResilienceInfrastructureRow,
            ResilienceOwnerKeys,
            ResilienceStockRow,
            count_normalized_rows,
            quantity_tenths,
        )
        from world.models import LifeStatus

        await self._assert_finalized_boundary_ready(allow_terminal=True)
        boundary_tick = self._ticks_committed
        if boundary_tick > 0:
            preceding = next(
                (
                    receipt
                    for receipt in self._finalized_tick_receipts
                    if receipt.resulting_tick == boundary_tick
                ),
                None,
            )
            if preceding is None:
                raise ResilienceEvidenceError("resilience_evidence_receipt_missing")
        else:
            preceding = None

        registrations = self._engine.ordered_registrations
        if len(registrations) > MAX_RESILIENCE_ROSTER:
            raise ResilienceEvidenceError("resilience_evidence_roster_overflow")

        live_hash = objective_projection_hash(
            self._engine.detached_objective_projection()
        )
        if boundary_tick == 0:
            body_hash: str | None = None
        else:
            assert preceding is not None
            if live_hash != preceding.objective_state_hash:
                raise ResilienceEvidenceError("resilience_evidence_body_hash_mismatch")
            body_hash = live_hash

        snapshot = engine_snapshot(
            self._engine,
            snapshot_id=SnapshotId(f"resilience-{self._run_id.value}-t{boundary_tick}"),
            next_tick=Tick(boundary_tick),
        )
        try:
            location_regions: dict[str, str] = {}
            region_spec = snapshot.regions_migration
            if region_spec is not None:
                for membership in region_spec.location_regions:
                    location_regions[membership.location_id.value] = (
                        membership.region_id
                    )

            body_by_id = {body.entity_id: body for body in snapshot.bodies}
            runtime_by_agent = {runtime.agent_id: runtime for runtime in self._runtimes}

            body_rows: list[ResilienceBodyRow] = []
            for registration in sorted(
                registrations, key=lambda item: item.entity_id.value
            ):
                body = body_by_id.get(registration.entity_id)
                if body is None:
                    raise ResilienceEvidenceError("resilience_evidence_invalid_input")
                living = body.life_status is LifeStatus.ALIVE
                region_id = location_regions.get(body.location_id.value)
                body_rows.append(
                    ResilienceBodyRow(
                        body_id=body.entity_id.value,
                        agent_id=registration.agent_id.value,
                        living=living,
                        held_item_count=len(body.inventory),
                        region_id=region_id,
                        location_id=body.location_id.value,
                    )
                )

            capacities = self._engine.detached_ecological_capacities()
            if capacities is None:
                ecology_channel = OwnerLaneState.OFF
                stock_rows: tuple[ResilienceStockRow, ...] = ()
            else:
                ecology_channel = OwnerLaneState.COMPLETE
                resource_by_id = {
                    resource.entity_id: resource for resource in snapshot.resources
                }
                if len(capacities) > MAX_RESILIENCE_MANAGED_STOCKS:
                    raise ResilienceEvidenceError("resilience_evidence_stock_overflow")
                built_stocks: list[ResilienceStockRow] = []
                for stock_id, capacity in capacities.items():
                    resource = resource_by_id.get(stock_id)
                    if resource is None:
                        raise ResilienceEvidenceError(
                            "resilience_evidence_invalid_input"
                        )
                    built_stocks.append(
                        ResilienceStockRow(
                            stock_id=stock_id.value,
                            resource_kind=resource.kind.value,
                            unit=resource.unit,
                            quantity_tenths=quantity_tenths(resource.quantity),
                            effective_capacity_tenths=capacity,
                            location_id=resource.location_id.value,
                        )
                    )
                stock_rows = tuple(built_stocks)

            if not self._engine.infrastructure_networks_active:
                infrastructure_channel = OwnerLaneState.OFF
                infra_rows: tuple[ResilienceInfrastructureRow, ...] = ()
            else:
                infrastructure_channel = OwnerLaneState.COMPLETE
                assets = snapshot.infrastructure or ()
                if len(assets) > MAX_RESILIENCE_INFRASTRUCTURE_ASSETS:
                    raise ResilienceEvidenceError("resilience_evidence_infra_overflow")
                infra_rows = tuple(
                    ResilienceInfrastructureRow(
                        asset_id=asset.asset_id.value,
                        kind=asset.kind.value,
                        location_id=asset.location_id.value,
                        endpoint_location_id=(
                            None
                            if asset.endpoint_location_id is None
                            else asset.endpoint_location_id.value
                        ),
                        status=asset.status.value,
                    )
                    for asset in sorted(assets, key=lambda item: item.asset_id.value)
                )

            from agents.models import AgentId

            owner_rows: list[ResilienceOwnerKeys] = []
            for body_row in body_rows:
                if not body_row.living:
                    continue
                runtime = runtime_by_agent.get(AgentId(body_row.agent_id))
                if runtime is None:
                    # Missing living runtime is not death; keep the body row and
                    # omit owner keys rather than inventing a dead owner.
                    continue
                if runtime.status is AgentRuntimeStatus.TERMINAL:
                    continue
                owner_rows.append(
                    cast(
                        ResilienceOwnerKeys,
                        runtime.export_resilience_owner_keys(
                            body_id=body_row.body_id, living=True
                        ),
                    )
                )
            owners = tuple(owner_rows)
            total = count_normalized_rows(
                bodies=tuple(body_rows),
                stocks=stock_rows,
                infrastructure=infra_rows,
                owners=owners,
            )
            if total > MAX_RESILIENCE_FRAME_ROWS:
                raise ResilienceEvidenceError("resilience_evidence_frame_overflow")
            facts = ResilienceBoundaryFacts(
                run_id=self._run_id.value,
                config_fingerprint=runner_config_fingerprint(self._config),
                boundary_tick=boundary_tick,
                revision=self._engine.revision.value,
                body_projection_hash=body_hash,
                history_length=self._engine.history_length,
                infrastructure_channel=infrastructure_channel,
                ecology_channel=ecology_channel,
                bodies=tuple(body_rows),
                stocks=stock_rows,
                infrastructure=infra_rows,
                owners=owners,
            )
        finally:
            del snapshot

        _LOG.debug(
            "resilience_boundary_exported run_id=%s boundary_tick=%s "
            "body_count=%s stock_count=%s infra_count=%s owner_count=%s",
            facts.run_id,
            facts.boundary_tick,
            len(facts.bodies),
            len(facts.stocks),
            len(facts.infrastructure),
            len(facts.owners),
        )
        return facts

    async def export_institution_network_boundary(
        self, *, include_controlled_custody: bool = False
    ) -> object:
        """Export a narrow institutional-network witness at a finalized boundary.

        Inspect-only: never advances ticks, installs sinks, or returns a
        ``WorldSnapshot`` / raw event history.
        """

        from simulation.institution_networks_evidence import (
            MAX_INSTITUTION_NETWORK_BOUNDARY_ROSTER,
            MAX_INSTITUTION_NETWORK_BOUNDARY_ROWS,
            InstitutionNetworkBatchReceipt,
            InstitutionNetworkBoundaryFacts,
            InstitutionNetworkCustodyRow,
            InstitutionNetworkEvidenceError,
            InstitutionNetworkKnowledgeRow,
            InstitutionNetworkMandateRow,
            InstitutionNetworkOwnerLedgerBundle,
            InstitutionNetworkRegistrationRow,
            InstitutionNetworkRepositoryRow,
            count_institution_network_boundary_rows,
        )
        from world.models import LifeStatus

        await self._assert_finalized_boundary_ready(allow_terminal=True)
        boundary_tick = self._ticks_committed
        if boundary_tick > 0:
            preceding = next(
                (
                    receipt
                    for receipt in self._finalized_tick_receipts
                    if receipt.resulting_tick == boundary_tick
                ),
                None,
            )
            if preceding is None:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_boundary_receipt_missing"
                )
        else:
            preceding = None

        registrations = self._engine.ordered_registrations
        if len(registrations) > MAX_INSTITUTION_NETWORK_BOUNDARY_ROSTER:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_roster_overflow"
            )

        live_hash = objective_projection_hash(
            self._engine.detached_objective_projection()
        )
        if boundary_tick == 0:
            body_hash: str | None = None
        else:
            assert preceding is not None
            if live_hash != preceding.objective_state_hash:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_boundary_hash_mismatch"
                )
            body_hash = live_hash

        body_by_id = {body.entity_id: body for body in self._engine.detached_bodies()}
        runtime_by_agent = {runtime.agent_id: runtime for runtime in self._runtimes}

        registration_rows: list[InstitutionNetworkRegistrationRow] = []
        owner_ledgers: list[InstitutionNetworkOwnerLedgerBundle] = []
        mandate_rows: list[InstitutionNetworkMandateRow] = []
        knowledge_rows: list[InstitutionNetworkKnowledgeRow] = []

        for registration in sorted(
            registrations, key=lambda item: item.entity_id.value
        ):
            body = body_by_id.get(registration.entity_id)
            if body is None:
                raise InstitutionNetworkEvidenceError(
                    "institution_networks_boundary_invalid_input"
                )
            living = body.life_status is LifeStatus.ALIVE
            registration_rows.append(
                InstitutionNetworkRegistrationRow(
                    entity_id=body.entity_id.value,
                    agent_id=registration.agent_id.value,
                    living=living,
                )
            )
            runtime = runtime_by_agent.get(registration.agent_id)
            if runtime is None or runtime.status is AgentRuntimeStatus.TERMINAL:
                continue
            checkpoint = runtime.export_runtime_checkpoint()
            owner_ledgers.append(
                InstitutionNetworkOwnerLedgerBundle(
                    agent_id=registration.agent_id.value,
                    organization_concepts=getattr(
                        checkpoint, "organization_concepts", None
                    ),
                    organization_operations=getattr(
                        checkpoint, "organization_operations", None
                    ),
                    representation=getattr(checkpoint, "representation", None),
                    practical_knowledge=getattr(
                        checkpoint, "practical_knowledge", None
                    ),
                )
            )
            representation = getattr(checkpoint, "representation", None)
            for mandate in getattr(representation, "mandates", ()) or ():
                status = getattr(getattr(mandate, "status", None), "value", None)
                if status is None:
                    status = str(getattr(mandate, "status", "") or "")
                if status != "recognized":
                    continue
                if bool(getattr(mandate, "revoked", False)):
                    continue
                representative = getattr(mandate, "representative_id", None)
                scope_subject = getattr(mandate, "scope_subject", None)
                if not isinstance(representative, str) or not representative:
                    continue
                if not isinstance(scope_subject, str) or not scope_subject:
                    continue
                end_tick = getattr(mandate, "end_tick", None)
                last_tick = boundary_tick if end_tick is None else int(end_tick)
                mandate_rows.append(
                    InstitutionNetworkMandateRow(
                        owner_agent_id=registration.agent_id.value,
                        representative_entity_id=representative,
                        status=status,
                        scope_subject=scope_subject,
                        first_tick=int(getattr(mandate, "start_tick", 0)),
                        last_tick=last_tick,
                    )
                )
            knowledge_ledger = getattr(checkpoint, "practical_knowledge", None)
            for entry in getattr(knowledge_ledger, "entries", ()) or ():
                teacher = getattr(entry, "teacher_agent_id", None)
                if teacher is None:
                    continue
                teacher_id = getattr(teacher, "value", teacher)
                if not isinstance(teacher_id, str) or not teacher_id:
                    continue
                capability = getattr(entry, "capability_anchor", None)
                if not isinstance(capability, str) or not capability:
                    continue
                evidence_refs = getattr(entry, "evidence_refs", ()) or ()
                teach_occurrence = ""
                for ref in evidence_refs:
                    if isinstance(ref, str) and ref:
                        teach_occurrence = ref
                        break
                if not teach_occurrence:
                    continue
                recipe = getattr(entry, "content_key", None)
                recipe_id = recipe if isinstance(recipe, str) and recipe else None
                knowledge_rows.append(
                    InstitutionNetworkKnowledgeRow(
                        owner_agent_id=registration.agent_id.value,
                        teacher_agent_id=teacher_id,
                        capability_anchor=capability,
                        teach_occurrence_id=teach_occurrence,
                        knowledge_entry_id=str(entry.entry_id),
                        acquired_tick=int(getattr(entry, "acquired_tick", 0)),
                        active=bool(getattr(entry, "active", False)),
                        recipe_id=recipe_id,
                    )
                )

        custody_rows: tuple[InstitutionNetworkCustodyRow, ...] = ()
        repository_rows: tuple[InstitutionNetworkRepositoryRow, ...] = ()
        if include_controlled_custody:
            objective = self._engine.detached_objective_facts()
            built_custody: list[InstitutionNetworkCustodyRow] = []
            for item in getattr(objective, "items", ()) or ():
                holder = getattr(item, "holder_id", None)
                if holder is None:
                    continue
                kind = getattr(getattr(item, "kind", None), "value", None)
                if kind is None:
                    kind = str(getattr(item, "kind", "item") or "item")
                built_custody.append(
                    InstitutionNetworkCustodyRow(
                        entity_id=item.entity_id.value
                        if hasattr(getattr(item, "entity_id", None), "value")
                        else str(item.entity_id),
                        holder_entity_id=holder.value
                        if hasattr(holder, "value")
                        else str(holder),
                        kind=str(kind),
                    )
                )
            custody_rows = tuple(
                sorted(
                    built_custody,
                    key=lambda row: (row.entity_id, row.holder_entity_id),
                )
            )
            built_repos: list[InstitutionNetworkRepositoryRow] = []
            for repository in getattr(objective, "repositories", ()) or ():
                repo_id = getattr(repository, "entity_id", None)
                repo_token = getattr(repo_id, "value", None)
                if repo_token is None:
                    repo_token = str(repo_id)
                kind = getattr(getattr(repository, "kind", None), "value", "repository")
                for member in getattr(repository, "members", ()) or ():
                    member_id = getattr(member, "entity_id", member)
                    member_token = (
                        member_id.value
                        if hasattr(member_id, "value")
                        else str(member_id)
                    )
                    built_repos.append(
                        InstitutionNetworkRepositoryRow(
                            repository_id=str(repo_token),
                            member_id=str(member_token),
                            kind=str(kind),
                        )
                    )
            repository_rows = tuple(
                sorted(
                    built_repos,
                    key=lambda row: (row.repository_id, row.member_id),
                )
            )

        batch_receipt: InstitutionNetworkBatchReceipt | None = None
        tick_result = self._engine.last_tick_result
        if boundary_tick > 0 and tick_result is not None:
            from simulation.runner_models import RunnerAttemptStatus

            attempt_id = None
            if self._attempt_receipts:
                latest = self._attempt_receipts[-1]
                if latest.status is RunnerAttemptStatus.FINALIZED:
                    attempt_ref = getattr(latest, "attempt_id", None)
                    attempt_id = getattr(attempt_ref, "value", None)
                    if attempt_id is None and attempt_ref is not None:
                        attempt_id = str(attempt_ref) or None
            occurrence_id = None
            if tick_result.events:
                first_event = tick_result.events[0].event
                occurrence_id = getattr(
                    getattr(first_event, "occurrence_id", None), "value", None
                )
            batch_receipt = InstitutionNetworkBatchReceipt(
                occurrence_tick=tick_result.tick.value,
                resulting_revision=tick_result.resulting_revision.value,
                event_count=len(tick_result.events),
                attempt_id=attempt_id,
                run_id=self._run_id.value,
                occurrence_id=occurrence_id,
            )

        total = count_institution_network_boundary_rows(
            registrations=tuple(registration_rows),
            mandates=tuple(mandate_rows),
            knowledge=tuple(knowledge_rows),
            custody=custody_rows,
            repositories=repository_rows,
        )
        if total > MAX_INSTITUTION_NETWORK_BOUNDARY_ROWS:
            raise InstitutionNetworkEvidenceError(
                "institution_networks_boundary_row_overflow"
            )

        facts = InstitutionNetworkBoundaryFacts(
            run_id=self._run_id.value,
            config_fingerprint=runner_config_fingerprint(self._config),
            boundary_tick=boundary_tick,
            revision=self._engine.revision.value,
            body_projection_hash=body_hash,
            history_length=self._engine.history_length,
            registrations=tuple(registration_rows),
            owner_ledgers=tuple(owner_ledgers),
            mandates=tuple(
                sorted(
                    mandate_rows,
                    key=lambda row: (
                        row.owner_agent_id,
                        row.representative_entity_id,
                        row.scope_subject,
                    ),
                )
            ),
            knowledge=tuple(
                sorted(
                    knowledge_rows,
                    key=lambda row: (
                        row.owner_agent_id,
                        row.knowledge_entry_id,
                    ),
                )
            ),
            custody=custody_rows,
            repositories=repository_rows,
            batch_receipt=batch_receipt,
        )
        _LOG.debug(
            "institution_network_boundary_exported run_id=%s boundary_tick=%s "
            "registration_count=%s mandate_count=%s knowledge_count=%s",
            facts.run_id,
            facts.boundary_tick,
            len(facts.registrations),
            len(facts.mandates),
            len(facts.knowledge),
        )
        return facts

    async def export_organization_lineage_boundary(self) -> object:
        """Export a narrow organization-lineage witness at a finalized boundary.

        Inspect-only: never advances ticks, installs sinks, or returns a
        ``WorldSnapshot`` / raw event history. Callers must opt in explicitly.
        """

        from simulation.organization_lineage_evidence import (
            OrganizationLineageBoundary,
            OrganizationLineageCoverageRow,
            OrganizationLineageEvidenceError,
            finalize_organization_lineage_boundary,
            project_organization_lineage_declarations,
            project_organization_lineage_owner,
            project_organization_lineage_physical_facts,
        )
        from simulation.runner_serialization import runner_config_fingerprint

        await self._assert_finalized_boundary_ready(allow_terminal=True)
        boundary_tick = self._ticks_committed
        if boundary_tick > 0:
            preceding = next(
                (
                    receipt
                    for receipt in self._finalized_tick_receipts
                    if receipt.resulting_tick == boundary_tick
                ),
                None,
            )
            if preceding is None:
                raise OrganizationLineageEvidenceError(
                    "organization_lineage_evidence_corrupt_batch"
                )
            live_hash = objective_projection_hash(
                self._engine.detached_objective_projection()
            )
            if live_hash != preceding.objective_state_hash:
                raise OrganizationLineageEvidenceError(
                    "organization_lineage_evidence_corrupt_batch"
                )

        registrations = self._engine.ordered_registrations
        runtime_by_agent = {runtime.agent_id: runtime for runtime in self._runtimes}
        coverage_rows: list[OrganizationLineageCoverageRow] = []
        concept_rows: list[object] = []
        native_edges: list[object] = []
        claim_rows: list[object] = []
        claim_anchor_kinds: dict[str, set[str]] = {
            "artifact": set(),
            "repository": set(),
        }

        for registration in sorted(
            registrations, key=lambda item: item.entity_id.value
        ):
            runtime = runtime_by_agent.get(registration.agent_id)
            owner_id = registration.agent_id.value
            if runtime is None:
                coverage, concepts, edges, claims = project_organization_lineage_owner(
                    run_id=self._run_id.value,
                    owner_agent_id=owner_id,
                    organization_concepts=None,
                    observed_boundary=boundary_tick,
                    coverage_status="owner_missing",
                )
                coverage_rows.append(coverage)
                continue
            if runtime.status is AgentRuntimeStatus.TERMINAL:
                coverage, concepts, edges, claims = project_organization_lineage_owner(
                    run_id=self._run_id.value,
                    owner_agent_id=owner_id,
                    organization_concepts=None,
                    observed_boundary=boundary_tick,
                    coverage_status="owner_terminal",
                )
                coverage_rows.append(coverage)
                continue
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "organization_concepts", None)
            if ledger is None:
                coverage, concepts, edges, claims = project_organization_lineage_owner(
                    run_id=self._run_id.value,
                    owner_agent_id=owner_id,
                    organization_concepts=None,
                    observed_boundary=boundary_tick,
                    coverage_status="owner_ledger_unavailable",
                )
                coverage_rows.append(coverage)
                continue
            coverage, concepts, edges, claims = project_organization_lineage_owner(
                run_id=self._run_id.value,
                owner_agent_id=owner_id,
                organization_concepts=ledger,
                observed_boundary=boundary_tick,
                coverage_status="captured",
            )
            coverage_rows.append(coverage)
            concept_rows.extend(concepts)
            native_edges.extend(edges)
            claim_rows.extend(claims)
            for concept in getattr(ledger, "concepts", ()) or ():
                for record in getattr(concept, "records", ()) or ():
                    kind = getattr(getattr(record, "record_kind", None), "value", None)
                    anchor = getattr(record, "anchor_id", None)
                    if kind in {"artifact", "repository"} and type(anchor) is str:
                        claim_anchor_kinds[kind].add(anchor)
                for resource in getattr(concept, "resources", ()) or ():
                    kind = getattr(
                        getattr(resource, "resource_kind", None), "value", None
                    )
                    anchor = getattr(resource, "anchor_id", None)
                    if kind in {"artifact", "repository"} and type(anchor) is str:
                        claim_anchor_kinds[kind].add(anchor)

        batch = None
        declarations: tuple[object, ...] = ()
        tick_result = self._engine.last_tick_result
        if boundary_tick > 0:
            if tick_result is None:
                raise OrganizationLineageEvidenceError(
                    "organization_lineage_evidence_corrupt_batch"
                )
            if tick_result.tick.value + 1 != boundary_tick:
                raise OrganizationLineageEvidenceError(
                    "organization_lineage_evidence_tick_mismatch"
                )
            if tick_result.resulting_revision.value != self._engine.revision.value:
                raise OrganizationLineageEvidenceError(
                    "organization_lineage_evidence_revision_mismatch"
                )
            batch = project_organization_lineage_declarations(
                tick_result,
                registrations,
                run_id=self._run_id.value,
                observed_boundary=boundary_tick,
            )
            declarations = batch.receipts

        physical_facts = project_organization_lineage_physical_facts(
            run_id=self._run_id.value,
            observed_boundary=boundary_tick,
            objective_facts=self._engine.detached_objective_facts(),
            claim_anchor_kinds={
                key: frozenset(values) for key, values in claim_anchor_kinds.items()
            },
        )

        facts = OrganizationLineageBoundary(
            run_id=self._run_id.value,
            config_fingerprint=runner_config_fingerprint(self._config),
            boundary_tick=boundary_tick,
            revision=self._engine.revision.value,
            coverage=tuple(sorted(coverage_rows, key=lambda row: row.owner_agent_id)),
            concepts=tuple(
                sorted(
                    concept_rows,  # type: ignore[arg-type]
                    key=lambda row: (row.owner_agent_id, row.organization_id),
                )
            ),
            native_edges=tuple(
                sorted(
                    native_edges,  # type: ignore[arg-type]
                    key=lambda row: (
                        row.owner_agent_id,
                        row.source_tick,
                        row.lineage_id,
                    ),
                )
            ),
            claims=tuple(
                sorted(
                    claim_rows,  # type: ignore[arg-type]
                    key=lambda row: (
                        row.owner_agent_id,
                        row.organization_id,
                        row.lane,
                        row.reference,
                    ),
                )
            ),
            declarations=tuple(declarations),  # type: ignore[arg-type]
            physical_facts=physical_facts,
            batch=batch,
        )
        facts = finalize_organization_lineage_boundary(facts)
        _LOG.debug(
            "organization_lineage_boundary_exported run_id=%s boundary_tick=%s "
            "concept_count=%s claim_count=%s declaration_count=%s "
            "physical_count=%s",
            facts.run_id,
            facts.boundary_tick,
            len(facts.concepts),
            len(facts.claims),
            len(facts.declarations),
            len(facts.physical_facts),
        )
        return facts

    async def export_organization_politics_boundary(self) -> object:
        """Export a narrow organization-politics witness at a finalized boundary.

        Inspect-only: never advances ticks, installs sinks, or returns a
        ``WorldSnapshot`` / raw event history.
        """

        from simulation.organization_politics_evidence import (
            OrganizationPoliticsBoundary,
            OrganizationPoliticsEvidenceError,
            PoliticsRegistrationRow,
            project_organization_politics_owner_scope,
            project_organization_politics_receipts,
        )
        from world.models import LifeStatus

        await self._assert_finalized_boundary_ready(allow_terminal=True)
        boundary_tick = self._ticks_committed
        if boundary_tick > 0:
            preceding = next(
                (
                    receipt
                    for receipt in self._finalized_tick_receipts
                    if receipt.resulting_tick == boundary_tick
                ),
                None,
            )
            if preceding is None:
                raise OrganizationPoliticsEvidenceError(
                    "organization_politics_evidence_corrupt_batch"
                )
            live_hash = objective_projection_hash(
                self._engine.detached_objective_projection()
            )
            if live_hash != preceding.objective_state_hash:
                raise OrganizationPoliticsEvidenceError(
                    "organization_politics_evidence_corrupt_batch"
                )

        registrations = self._engine.ordered_registrations
        body_by_id = {body.entity_id: body for body in self._engine.detached_bodies()}
        runtime_by_agent = {runtime.agent_id: runtime for runtime in self._runtimes}

        registration_rows: list[PoliticsRegistrationRow] = []
        scope_rows: list[object] = []
        office_rows: list[object] = []
        coverage_codes: set[str] = set()

        for registration in sorted(
            registrations, key=lambda item: item.entity_id.value
        ):
            body = body_by_id.get(registration.entity_id)
            if body is None:
                raise OrganizationPoliticsEvidenceError(
                    "organization_politics_evidence_invalid_input"
                )
            living = body.life_status is LifeStatus.ALIVE
            registration_rows.append(
                PoliticsRegistrationRow(
                    entity_id=body.entity_id.value,
                    agent_id=registration.agent_id.value,
                    living=living,
                )
            )
            runtime = runtime_by_agent.get(registration.agent_id)
            if runtime is None:
                coverage_codes.add("owner_runtime_missing")
                continue
            if runtime.status is AgentRuntimeStatus.TERMINAL:
                coverage_codes.add("owner_runtime_terminal")
                continue
            checkpoint = runtime.export_runtime_checkpoint()
            owner_scope, owner_offices, owner_coverage = (
                project_organization_politics_owner_scope(
                    owner_agent_id=registration.agent_id.value,
                    organization_concepts=getattr(
                        checkpoint, "organization_concepts", None
                    ),
                    office_concepts=getattr(checkpoint, "office_concepts", None),
                )
            )
            scope_rows.extend(owner_scope)
            office_rows.extend(owner_offices)
            coverage_codes.update(owner_coverage)

        batch = None
        tick_result = self._engine.last_tick_result
        if boundary_tick > 0:
            if tick_result is None:
                raise OrganizationPoliticsEvidenceError(
                    "organization_politics_evidence_corrupt_batch"
                )
            if tick_result.tick.value + 1 != boundary_tick:
                raise OrganizationPoliticsEvidenceError(
                    "organization_politics_evidence_tick_mismatch"
                )
            if tick_result.resulting_revision.value != self._engine.revision.value:
                raise OrganizationPoliticsEvidenceError(
                    "organization_politics_evidence_revision_mismatch"
                )
            batch = project_organization_politics_receipts(
                tick_result,
                registrations,
                run_id=self._run_id.value,
            )

        facts = OrganizationPoliticsBoundary(
            run_id=self._run_id.value,
            boundary_tick=boundary_tick,
            revision=self._engine.revision.value,
            registrations=tuple(registration_rows),
            scope_rows=tuple(
                sorted(
                    scope_rows,  # type: ignore[arg-type]
                    key=lambda row: (row.owner_agent_id, row.concept_id),
                )
            ),
            offices=tuple(
                sorted(
                    office_rows,  # type: ignore[arg-type]
                    key=lambda row: (row.owner_agent_id, row.office_id),
                )
            ),
            batch=batch,
            coverage_reason_codes=tuple(sorted(coverage_codes)),
        )
        _LOG.debug(
            "organization_politics_boundary_exported run_id=%s boundary_tick=%s "
            "registration_count=%s scope_count=%s office_count=%s "
            "receipt_count=%s coverage_codes=%s",
            facts.run_id,
            facts.boundary_tick,
            len(facts.registrations),
            len(facts.scope_rows),
            len(facts.offices),
            0 if facts.batch is None else len(facts.batch.receipts),
            len(facts.coverage_reason_codes),
        )
        return facts

    async def export_ideology_belief_boundary(
        self, *, codebook: BeliefThemeCodebook
    ) -> IdeologyBeliefBoundary:
        """Export one detached belief-evidence boundary for research analysis.

        Inspect-only: never advances ticks, installs sinks, mutates subjective
        state, or returns raw events/memories. Analysis receives only neutral
        evidence DTOs.
        """

        from memory import (
            BeliefActivationState,
            canonical_claim_identity,
            transmission_root_for_trace,
        )
        from memory.models import MemoryRunId, MemorySourceKind
        from simulation.ideology_belief_evidence import (
            MAX_BOUNDARY_HISTORY_CALLS,
            MAX_BOUNDARY_MEMORY_LOOKUPS,
            MAX_BOUNDARY_REVISIONS,
            ActivationSupport,
            ActivationWitness,
            BeliefThemeCodebook,
            DeliveryProjection,
            IdeologyBeliefBoundary,
            IdeologyBeliefCoverage,
            IdeologyBeliefEvidenceError,
            project_addressed_deliveries,
            project_owner_beliefs,
            trace_supports_semantic_claim,
        )
        from world.models import LifeStatus

        if type(codebook) is not BeliefThemeCodebook:
            raise IdeologyBeliefEvidenceError(
                "ideology_belief_evidence_invalid_codebook"
            )

        await self._assert_finalized_boundary_ready(allow_terminal=True)
        boundary_tick = self._ticks_committed
        boundary_revision = self._engine.revision.value

        tick_result = None
        delivery_projection = DeliveryProjection(deliveries=())
        if boundary_tick > 0:
            if not self._finalized_tick_receipts:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_corrupt_batch"
                )
            receipt = self._finalized_tick_receipts[-1]
            tick_result = self._engine.last_tick_result
            if tick_result is None:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_corrupt_batch"
                )
            if (
                receipt.tick != boundary_tick - 1
                or receipt.resulting_tick != boundary_tick
                or receipt.resulting_revision != boundary_revision
                or receipt.base_revision != tick_result.base_revision.value
                or receipt.resulting_revision != tick_result.resulting_revision.value
                or receipt.event_count != len(tick_result.events)
            ):
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_corrupt_batch"
                )
            live_hash = objective_projection_hash(
                self._engine.detached_objective_projection()
            )
            if live_hash != receipt.objective_state_hash:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_corrupt_batch"
                )
            seen_event_ids: set[str] = set()
            for record in tick_result.events:
                event = record.event
                if event.run_id != self._run_id.value:
                    raise IdeologyBeliefEvidenceError(
                        "ideology_belief_evidence_run_mismatch"
                    )
                if event.tick != boundary_tick - 1:
                    raise IdeologyBeliefEvidenceError(
                        "ideology_belief_evidence_tick_mismatch"
                    )
                if event.resulting_revision.value != boundary_revision:
                    raise IdeologyBeliefEvidenceError(
                        "ideology_belief_evidence_revision_mismatch"
                    )
                if event.event_id.value in seen_event_ids:
                    raise IdeologyBeliefEvidenceError(
                        "ideology_belief_evidence_duplicate_event"
                    )
                seen_event_ids.add(event.event_id.value)
            delivery_projection = project_addressed_deliveries(
                tick_result,
                self._engine.ordered_registrations,
                run_id=self._run_id.value,
                codebook=codebook,
            )

        registrations = self._engine.ordered_registrations
        body_by_id = {body.entity_id: body for body in self._engine.detached_bodies()}
        runtime_by_agent = {runtime.agent_id: runtime for runtime in self._runtimes}
        bundle_by_agent = {bundle.runtime.agent_id: bundle for bundle in self._agents}
        entity_to_agent = {
            registration.entity_id.value: registration.agent_id.value
            for registration in registrations
        }
        expected_run = MemoryRunId(self._run_id.value)

        living: list[str] = []
        portfolios: list[object] = []
        witnesses: list[ActivationWitness] = []
        coverage_codes: set[str] = set()
        native_heads = 0
        coded_rows = 0
        inactive_heads = 0
        opaque_rows = 0
        unmatched_rows = 0
        duplicate_projections = 0
        below_threshold = 0
        missing_owners = 0
        missing_histories = 0
        missing_supports = 0
        ambiguous_activations = 0
        history_calls = 0
        revision_total = 0
        memory_lookup: dict[tuple[str, str], MemoryTrace | None] = {}

        for registration in sorted(registrations, key=lambda item: item.agent_id.value):
            body = body_by_id.get(registration.entity_id)
            if body is None:
                raise IdeologyBeliefEvidenceError(
                    "ideology_belief_evidence_corrupt_batch"
                )
            if body.life_status is not LifeStatus.ALIVE:
                continue
            owner_id = registration.agent_id.value
            living.append(owner_id)
            runtime = runtime_by_agent.get(registration.agent_id)
            bundle = bundle_by_agent.get(registration.agent_id)
            if (
                runtime is None
                or bundle is None
                or runtime.status is not AgentRuntimeStatus.ACTIVE
            ):
                missing_owners += 1
                coverage_codes.add("owner_runtime_missing")
                continue
            scope = bundle.bundle.scope
            if scope.run_id != expected_run or scope.owner_id != registration.agent_id:
                raise IdeologyBeliefEvidenceError("ideology_belief_evidence_ownership")
            try:
                semantic_heads = await bundle.bundle.belief.snapshot()
                legacy_beliefs = runtime._snapshot_legacy_beliefs_for_research()
            except Exception:
                missing_owners += 1
                coverage_codes.add("owner_portfolio_unavailable")
                continue
            portfolio = project_owner_beliefs(
                owner_id, legacy_beliefs, semantic_heads, codebook
            )
            portfolios.append(portfolio)
            native_heads += portfolio.counts.native_heads
            coded_rows += portfolio.counts.coded_rows
            inactive_heads += portfolio.counts.inactive_heads
            opaque_rows += portfolio.counts.opaque_rows
            unmatched_rows += portfolio.counts.unmatched_rows
            duplicate_projections += portfolio.counts.duplicate_projections
            below_threshold += portfolio.counts.below_threshold

            ordered_heads = sorted(
                semantic_heads, key=lambda head: head.belief_id.value
            )
            for head in ordered_heads:
                if (
                    head.activation_state is not BeliefActivationState.ACTIVE
                    or head.updated_tick != boundary_tick - 1
                ):
                    continue
                atom = codebook.match_semantic(head.claim)
                if atom is None:
                    continue
                if history_calls >= MAX_BOUNDARY_HISTORY_CALLS:
                    raise IdeologyBeliefEvidenceError("ideology_belief_evidence_quota")
                history_calls += 1
                try:
                    history = await bundle.bundle.belief.history(head.belief_id)
                except Exception:
                    history = None
                if history is None:
                    missing_histories += 1
                    coverage_codes.add("activation_history_missing")
                    continue
                revision_total += len(history.revisions)
                if revision_total > MAX_BOUNDARY_REVISIONS:
                    raise IdeologyBeliefEvidenceError("ideology_belief_evidence_quota")
                if history.belief != head:
                    raise IdeologyBeliefEvidenceError(
                        "ideology_belief_evidence_corrupt_batch"
                    )
                identity = canonical_claim_identity(head.claim)
                candidates = [
                    revision
                    for revision in history.revisions
                    if revision.logical_tick == boundary_tick - 1
                    and revision.activation_state is BeliefActivationState.ACTIVE
                    and canonical_claim_identity(revision.claim) == identity
                ]
                if len(candidates) > 1:
                    ambiguous_activations += 1
                    coverage_codes.add("activation_ambiguous")
                    continue
                if not candidates:
                    missing_histories += 1
                    coverage_codes.add("activation_history_missing")
                    continue
                revision = candidates[0]
                if revision.revision_id != history.revisions[-1].revision_id:
                    ambiguous_activations += 1
                    coverage_codes.add("activation_ambiguous")
                    continue
                previous = (
                    history.revisions[revision.ordinal - 1]
                    if revision.ordinal > 0
                    else None
                )
                if (
                    previous is not None
                    and previous.activation_state is BeliefActivationState.ACTIVE
                    and canonical_claim_identity(previous.claim) == identity
                ):
                    continue
                previous_support: set[str] = set()
                if (
                    previous is not None
                    and canonical_claim_identity(previous.claim) == identity
                ):
                    previous_support = {
                        contribution.memory_id.value
                        for contribution in previous.evidence.supporting
                    }
                semantic_claim = codebook.semantic_claim_for_atom(atom)
                if semantic_claim is None:
                    continue
                supports: list[ActivationSupport] = []
                unresolved = 0
                for contribution in revision.evidence.supporting:
                    if contribution.memory_id.value in previous_support:
                        continue
                    key = (owner_id, contribution.memory_id.value)
                    if key not in memory_lookup:
                        if len(memory_lookup) >= MAX_BOUNDARY_MEMORY_LOOKUPS:
                            raise IdeologyBeliefEvidenceError(
                                "ideology_belief_evidence_quota"
                            )
                        try:
                            memory_lookup[key] = await bundle.bundle.memory.get(
                                contribution.memory_id
                            )
                        except Exception:
                            memory_lookup[key] = None
                    trace = memory_lookup[key]
                    if trace is None:
                        unresolved += 1
                        missing_supports += 1
                        continue
                    if (
                        trace.owner_id != registration.agent_id
                        or trace.provenance.kind is not MemorySourceKind.COMMUNICATED
                    ):
                        continue
                    transmission = trace.provenance.transmission
                    if transmission is None:
                        continue
                    if (
                        trace.lineage.reconstruction_id is not None
                        or trace.lineage.source_memory_ids
                        or trace.created_tick != revision.logical_tick
                    ):
                        continue
                    event_id = trace.provenance.observed_source_id
                    speaker_entity = trace.provenance.speaker_id
                    if event_id is None or speaker_entity is None:
                        unresolved += 1
                        missing_supports += 1
                        continue
                    speaker_agent = entity_to_agent.get(speaker_entity.value)
                    if speaker_agent is None:
                        unresolved += 1
                        missing_supports += 1
                        continue
                    if not trace_supports_semantic_claim(trace, semantic_claim):
                        continue
                    root = transmission_root_for_trace(trace)
                    if contribution.lineage_root_id != root:
                        unresolved += 1
                        missing_supports += 1
                        continue
                    supports.append(
                        ActivationSupport(
                            event_id=event_id.value,
                            speaker_id=speaker_agent,
                            communication_id=transmission.communication_id,
                            transmission_root_id=root.value,
                            declared_root=transmission.transmission_root_id,
                            source_tick=trace.provenance.source_tick,
                            memory_id=trace.memory_id.value,
                        )
                    )
                witnesses.append(
                    ActivationWitness(
                        owner_id=owner_id,
                        belief_id=head.belief_id.value,
                        revision_id=revision.revision_id.value,
                        atom=atom,
                        logical_tick=revision.logical_tick,
                        supports=tuple(supports),
                        unresolved_support_count=unresolved,
                    )
                )

        if (
            self._ticks_committed != boundary_tick
            or self._engine.tick.value != boundary_tick
            or self._engine.revision.value != boundary_revision
        ):
            raise IdeologyBeliefEvidenceError("ideology_belief_evidence_cursor_changed")

        coverage = IdeologyBeliefCoverage(
            living_owners=len(living),
            observed_owners=len(portfolios),
            native_heads=native_heads,
            coded_rows=coded_rows,
            inactive_heads=inactive_heads,
            opaque_rows=opaque_rows,
            unmatched_rows=unmatched_rows,
            duplicate_projections=duplicate_projections,
            below_threshold=below_threshold,
            missing_owners=missing_owners,
            missing_histories=missing_histories,
            missing_supports=missing_supports,
            ambiguous_activations=ambiguous_activations,
        )
        facts = IdeologyBeliefBoundary(
            run_id=self._run_id.value,
            boundary_tick=boundary_tick,
            revision=boundary_revision,
            codebook_digest=codebook.digest,
            living_owners=tuple(living),
            portfolios=tuple(portfolios),  # type: ignore[arg-type]
            activation_witnesses=tuple(witnesses),
            deliveries=delivery_projection.deliveries,
            coverage=coverage,
            coverage_codes=tuple(coverage_codes),
        )
        _LOG.debug(
            "ideology_belief_boundary_exported run_id=%s boundary_tick=%s "
            "living=%s observed=%s coded=%s witnesses=%s deliveries=%s "
            "missing_owners=%s missing_histories=%s missing_supports=%s",
            facts.run_id,
            facts.boundary_tick,
            len(facts.living_owners),
            len(facts.portfolios),
            facts.coverage.coded_rows,
            len(facts.activation_witnesses),
            len(facts.deliveries),
            facts.coverage.missing_owners,
            facts.coverage.missing_histories,
            facts.coverage.missing_supports,
        )
        return facts

    async def export_religion_like_boundary(
        self, *, study: ReligionLikeStudy
    ) -> ReligionLikeBoundary:
        """Export one detached religion-like evidence boundary for research.

        Inspect-only: never advances ticks, installs sinks, mutates subjective
        state, or returns raw events/checkpoints. Analysis receives only
        neutral coded evidence and coverage markers.
        """

        from simulation.religion_like_evidence import (
            MAX_BOUNDARY_OWNERS,
            CodedEvidenceRow,
            NativeScanBudget,
            OwnerLaneCoverage,
            ReligionLikeBoundary,
            ReligionLikeEvidenceError,
            ReligionLikeStudy,
            project_religion_like_owner,
        )
        from simulation.run_control import AgentRuntimeCheckpoint
        from world.models import LifeStatus

        if type(study) is not ReligionLikeStudy:
            raise ReligionLikeEvidenceError("religion_like_evidence_invalid_study")

        await self._assert_finalized_boundary_ready(allow_terminal=True)
        boundary_tick = self._ticks_committed
        boundary_revision = self._engine.revision.value

        if boundary_tick > 0:
            if not self._finalized_tick_receipts:
                raise ReligionLikeEvidenceError("religion_like_evidence_corrupt_batch")
            receipt = self._finalized_tick_receipts[-1]
            tick_result = self._engine.last_tick_result
            if tick_result is None:
                raise ReligionLikeEvidenceError("religion_like_evidence_corrupt_batch")
            if (
                receipt.tick != boundary_tick - 1
                or receipt.resulting_tick != boundary_tick
                or receipt.resulting_revision != boundary_revision
                or receipt.base_revision != tick_result.base_revision.value
                or receipt.resulting_revision != tick_result.resulting_revision.value
                or receipt.event_count != len(tick_result.events)
            ):
                raise ReligionLikeEvidenceError("religion_like_evidence_corrupt_batch")
            live_hash = objective_projection_hash(
                self._engine.detached_objective_projection()
            )
            if live_hash != receipt.objective_state_hash:
                raise ReligionLikeEvidenceError("religion_like_evidence_corrupt_batch")
            seen_event_ids: set[str] = set()
            for record in tick_result.events:
                event = record.event
                if event.run_id != self._run_id.value:
                    raise ReligionLikeEvidenceError(
                        "religion_like_evidence_run_mismatch"
                    )
                if event.tick != boundary_tick - 1:
                    raise ReligionLikeEvidenceError(
                        "religion_like_evidence_native_tick_mismatch"
                    )
                if event.resulting_revision.value != boundary_revision:
                    raise ReligionLikeEvidenceError(
                        "religion_like_evidence_revision_mismatch"
                    )
                if event.event_id.value in seen_event_ids:
                    raise ReligionLikeEvidenceError(
                        "religion_like_evidence_duplicate_event"
                    )
                seen_event_ids.add(event.event_id.value)

        registrations = self._engine.ordered_registrations
        bodies = self._engine.detached_bodies()
        body_by_id = {body.entity_id: body for body in bodies}
        if len(body_by_id) != len(bodies):
            raise ReligionLikeEvidenceError("religion_like_evidence_corrupt_batch")
        runtime_by_agent = {runtime.agent_id: runtime for runtime in self._runtimes}
        if len(runtime_by_agent) != len(self._runtimes):
            raise ReligionLikeEvidenceError("religion_like_evidence_corrupt_batch")
        seen_entities: set[object] = set()
        seen_agents: set[object] = set()
        living: list[str] = []
        selected_lanes = study.selected_lanes
        budget = NativeScanBudget()
        rows: list[CodedEvidenceRow] = []
        coverage: list[OwnerLaneCoverage] = []

        for registration in sorted(registrations, key=lambda item: item.agent_id.value):
            if (
                registration.entity_id in seen_entities
                or registration.agent_id in seen_agents
            ):
                raise ReligionLikeEvidenceError("religion_like_evidence_corrupt_batch")
            seen_entities.add(registration.entity_id)
            seen_agents.add(registration.agent_id)
            body = body_by_id.get(registration.entity_id)
            if body is None:
                raise ReligionLikeEvidenceError("religion_like_evidence_corrupt_batch")
            if body.life_status is not LifeStatus.ALIVE:
                continue
            owner_id = registration.agent_id.value
            living.append(owner_id)
            if len(living) > MAX_BOUNDARY_OWNERS:
                raise ReligionLikeEvidenceError("religion_like_evidence_quota")
            runtime = runtime_by_agent.get(registration.agent_id)
            if runtime is None:
                reason = "owner_missing"
            elif runtime.status is not AgentRuntimeStatus.ACTIVE:
                reason = "owner_inactive"
            else:
                budget.charge(1)
                checkpoint = runtime.export_runtime_checkpoint()
                if type(checkpoint) is not AgentRuntimeCheckpoint:
                    raise ReligionLikeEvidenceError(
                        "religion_like_evidence_corrupt_batch"
                    )
                projection = project_religion_like_owner(
                    checkpoint,
                    run_id=self._run_id.value,
                    owner_id=owner_id,
                    boundary_tick=boundary_tick,
                    study=study,
                    budget=budget,
                )
                rows.extend(projection.rows)
                coverage.extend(projection.coverage)
                continue
            for lane in selected_lanes:
                coverage.append(
                    OwnerLaneCoverage(
                        owner_id=owner_id,
                        lane=lane,
                        status="unavailable",
                        reason_code=reason,
                    )
                )

        if (
            self._ticks_committed != boundary_tick
            or self._engine.tick.value != boundary_tick
            or self._engine.revision.value != boundary_revision
        ):
            raise ReligionLikeEvidenceError("religion_like_evidence_cursor_changed")
        if len(coverage) != len(living) * len(selected_lanes):
            raise ReligionLikeEvidenceError(
                "religion_like_evidence_incomplete_coverage"
            )

        facts = ReligionLikeBoundary(
            run_id=self._run_id.value,
            boundary_tick=boundary_tick,
            revision=boundary_revision,
            study_digest=study.digest,
            living_owners=tuple(living),
            rows=tuple(rows),
            coverage=tuple(coverage),
        )
        _LOG.debug(
            "religion_like_boundary_exported run_id=%s boundary_tick=%s "
            "living=%s rows=%s",
            facts.run_id,
            facts.boundary_tick,
            len(facts.living_owners),
            len(facts.rows),
        )
        return facts

    def export_runtime_checkpoint(self) -> RunnerRuntimeCheckpoint:
        """Export rehydratable runner state (no subjective payloads)."""
        if self._event_driven_attempt is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.FINALIZATION_RECOVERY_REQUIRED,
                stage="event_driven_checkpoint",
            )
        pending_tick = None
        pending_count = 0
        states = tuple(
            runtime.export_runtime_checkpoint() for runtime in self._runtimes
        )
        control_state: GenerationalControlState | None = None
        if self._config.generational_run is not None:
            stage = self._generational_boundary_stage
            control_state = GenerationalControlState(
                boundary_stage=stage,
                boundary_tick=self._ticks_committed,
                terminal_receipt=self._terminal_receipt,
                stop_evidence=self._stop_evidence,
                attempt_receipts=tuple(self._attempt_receipts),
                finished_result=self._finished_result,
                progress=self._generational_progress,
                published_boundaries=tuple(sorted(self._published_boundaries)),
                criterion_decisions=tuple(
                    CachedCriterionDecision(
                        boundary_tick=boundary_tick,
                        criterion_id=criterion_id,
                        version=version,
                        matched=bool(getattr(decision, "matched", False)),
                        measurements=tuple(getattr(decision, "measurements", ())),
                    )
                    for (
                        boundary_tick,
                        criterion_id,
                        version,
                    ), decision in sorted(self._criterion_decisions.items())
                    if boundary_tick == self._ticks_committed
                ),
            )
        scheduler = self._config.event_driven_cognition
        routine_checkpoint = None
        if self._routine_enabled:
            assert self._config.routine_policy is not None
            routine_checkpoint = RoutinePolicyCheckpoint(
                self._ticks_committed,
                self._config.routine_policy.policy_id,
                tuple(
                    sorted(
                        self._routine_states.items(),
                        key=lambda row: row[0].value,
                    )
                ),
            )
        return RunnerRuntimeCheckpoint(
            run_id=self._run_id,
            ticks_committed=self._ticks_committed,
            engine_tick=self._engine.tick.value,
            engine_revision=self._engine.revision.value,
            runtime_states=states,  # type: ignore[arg-type]
            finalized_tick_receipts=tuple(self._finalized_tick_receipts),
            goal_transition_receipts=tuple(self._goal_transition_receipts),
            cognition_counters=self._cognition_counters,
            pending_tick=pending_tick,
            pending_count=pending_count,
            generational_control_state=control_state,
            event_driven_cognition_state=(
                None
                if scheduler is None
                else EventDrivenCognitionCheckpoint(
                    self._ticks_committed,
                    scheduler,
                    tuple(
                        sorted(
                            self._event_driven_wake_states.items(),
                            key=lambda row: row[0].value,
                        )
                    ),
                    self._event_driven_newly_bound,
                    self._scheduler_schedule_sha256,
                )
            ),
            routine_policy_state=routine_checkpoint,
        )

    async def export_regional_destination_traces(
        self,
    ) -> tuple[MemoryTrace, ...] | None:
        """Return detached owner-scoped destination traces for post-run analysis."""
        if self._config.regions_migration is None:
            return None
        traces: list[MemoryTrace] = []
        for bundle in self._agents:
            owner_id = bundle.runtime.agent.agent_id
            for trace in await bundle.memory_service.snapshot():
                if "destination" not in trace.context.tags:
                    continue
                if trace.owner_id != owner_id:
                    _LOG.error(
                        "regional_destination_export_owner_mismatch "
                        "owner_id=%s reason_code=ownership",
                        owner_id.value,
                    )
                    raise RunnerConstructionError(
                        RunnerConstructionErrorCode.OWNERSHIP,
                        stage="regional_destination_export",
                    )
                traces.append(trace)
        traces.sort(
            key=lambda trace: (
                trace.owner_id.value,
                trace.created_tick,
                trace.memory_id.value,
            )
        )
        _LOG.debug(
            "regional_destination_traces_exported owner_count=%s trace_count=%s",
            len(self._agents),
            len(traces),
        )
        return tuple(traces)

    def apply_runtime_checkpoint(self, checkpoint: RunnerRuntimeCheckpoint) -> None:
        """Restore runner cursors and per-owner runtime state after construction."""
        if type(checkpoint) is not RunnerRuntimeCheckpoint:
            raise TypeError("checkpoint must be RunnerRuntimeCheckpoint")
        if checkpoint.run_id != self._run_id:
            raise ValueError("run_id mismatch")
        if self._event_driven_attempt is not None:
            raise ValueError("event_driven_checkpoint_mismatch")
        scheduler = _validate_event_driven_checkpoint(
            self._config, self._engine, checkpoint
        )
        routine_checkpoint = checkpoint.routine_policy_state
        if self._routine_enabled:
            if routine_checkpoint is None:
                raise ValueError("routine_checkpoint_required")
            assert self._config.routine_policy is not None
            if routine_checkpoint.policy_id != self._config.routine_policy.policy_id:
                raise ValueError("routine_checkpoint_policy_mismatch")
            if routine_checkpoint.boundary_tick != checkpoint.ticks_committed:
                raise ValueError("routine_checkpoint_boundary_mismatch")
            roster = {runtime.agent_id for runtime in self._runtimes}
            if any(owner not in roster for owner, _state in routine_checkpoint.rows):
                raise ValueError("routine_checkpoint_owner_mismatch")
        elif routine_checkpoint is not None:
            raise ValueError("routine_checkpoint_unexpected")
        for state in checkpoint.runtime_states:
            ledger = getattr(state, "office_concepts", None)
            if (
                ledger is not None
                and getattr(ledger, "owner_id", None) != state.agent_id
            ):
                raise ValueError("office ledger owner_id mismatch")
            decision_ledger = getattr(state, "collective_decisions", None)
            if (
                decision_ledger is not None
                and getattr(decision_ledger, "owner_id", None) != state.agent_id
            ):
                raise ValueError("collective decision ledger owner_id mismatch")
            mediation_ledger = getattr(state, "mediation", None)
            if mediation_ledger is not None:
                from agents.cognition.configuration import CognitionMediationMode
                from agents.cognition.mediation import MediationLedger

                if type(mediation_ledger) is not MediationLedger:
                    raise TypeError("mediation ledger invalid type")
                if mediation_ledger.owner_id != state.agent_id:
                    raise ValueError("mediation ledger owner_id mismatch")
                runtime = next(
                    (
                        item
                        for item in self._runtimes
                        if item.agent_id == state.agent_id
                    ),
                    None,
                )
                mode = getattr(
                    getattr(runtime, "cognitive_loop", None),
                    "_mediation_mode",
                    None,
                )
                if mode is None:
                    mode = getattr(
                        getattr(runtime, "_loop", None),
                        "_mediation_mode",
                        CognitionMediationMode.DISABLED,
                    )
                if mode is not CognitionMediationMode.DETERMINISTIC:
                    raise ValueError("mediation ledger for disabled owner")
        from agents.cognition.configuration import (
            CognitionInstitutionalMemoryMode,
        )
        from agents.cognition.institutional_memory import InstitutionalMemoryLedger

        for state in checkpoint.runtime_states:
            ledger = getattr(state, "institutional_memory", None)
            if ledger is None:
                continue
            if type(ledger) is not InstitutionalMemoryLedger:
                raise TypeError("institutional_memory ledger invalid type")
            if ledger.owner_id != state.agent_id:
                raise ValueError("institutional memory ledger owner_id mismatch")
            runtime = next(
                (item for item in self._runtimes if item.agent_id == state.agent_id),
                None,
            )
            mode = getattr(
                getattr(runtime, "_loop", None),
                "_institutional_memory_mode",
                CognitionInstitutionalMemoryMode.DISABLED,
            )
            if mode is not CognitionInstitutionalMemoryMode.DETERMINISTIC:
                raise ValueError("institutional memory ledger for disabled owner")
        from agents.cognition.configuration import (
            CognitionInstitutionalDecayMode,
        )
        from agents.cognition.institutional_decay import InstitutionDecayLedger

        for state in checkpoint.runtime_states:
            ledger = getattr(state, "institutional_decay", None)
            if ledger is None:
                continue
            if type(ledger) is not InstitutionDecayLedger:
                raise TypeError("institutional_decay ledger invalid type")
            if ledger.owner_id != state.agent_id:
                raise ValueError("institutional decay ledger owner_id mismatch")
            runtime = next(
                (item for item in self._runtimes if item.agent_id == state.agent_id),
                None,
            )
            mode = getattr(
                getattr(runtime, "_loop", None),
                "_institutional_decay_mode",
                CognitionInstitutionalDecayMode.DISABLED,
            )
            if mode is not CognitionInstitutionalDecayMode.DETERMINISTIC:
                raise ValueError("institutional decay ledger for disabled owner")
            concepts = getattr(state, "institution_concepts", None)
            if concepts is not None:
                groups = {
                    getattr(concept, "group_key", None)
                    for concept in getattr(concepts, "concepts", ())
                }
                if any(binding.group_key not in groups for binding in ledger.bindings):
                    raise ValueError("institutional decay binding group mismatch")
        from agents.cognition.accounting_ledgers import AccountingLedger
        from agents.cognition.configuration import CognitionOrganizationMode
        from agents.cognition.credit_relationships import (
            CreditRelationshipLedger,
        )
        from agents.cognition.emergent_prices import EmergentPriceLedger
        from agents.cognition.formal_rules import FormalRuleLedger
        from agents.cognition.market_institutions import MarketInstitutionLedger
        from agents.cognition.organization_agency import OrganizationAgencyLedger
        from agents.cognition.organization_concepts import OrganizationConceptLedger
        from agents.cognition.organization_operations import OrganizationOperationLedger

        for state in checkpoint.runtime_states:
            market_ledger = getattr(state, "market_institutions", None)
            if market_ledger is not None:
                if type(market_ledger) is not MarketInstitutionLedger:
                    raise TypeError("market institution ledger invalid type")
                if market_ledger.owner_id != state.agent_id:
                    raise ValueError("market institution ledger owner_id mismatch")
            price_ledger = getattr(state, "emergent_prices", None)
            if price_ledger is not None:
                if type(price_ledger) is not EmergentPriceLedger:
                    raise TypeError("emergent price ledger invalid type")
                if price_ledger.owner_id != state.agent_id:
                    raise ValueError("emergent price ledger owner_id mismatch")
            credit_ledger = getattr(state, "credit_relationships", None)
            if credit_ledger is not None:
                if type(credit_ledger) is not CreditRelationshipLedger:
                    raise TypeError("credit relationship ledger invalid type")
                if credit_ledger.owner_id != state.agent_id:
                    raise ValueError("credit relationship ledger owner_id mismatch")
            accounting_ledger = getattr(state, "accounting_ledger", None)
            if accounting_ledger is not None:
                if type(accounting_ledger) is not AccountingLedger:
                    raise TypeError("accounting ledger invalid type")
                if accounting_ledger.owner_id != state.agent_id:
                    raise ValueError("accounting ledger owner_id mismatch")
            agency_ledger = getattr(state, "organization_agency", None)
            if agency_ledger is not None:
                if type(agency_ledger) is not OrganizationAgencyLedger:
                    raise TypeError("organization agency ledger invalid type")
                if agency_ledger.owner_id != state.agent_id:
                    raise ValueError("organization agency ledger owner_id mismatch")
            formal_ledger = getattr(state, "formal_rules", None)
            if formal_ledger is not None:
                if type(formal_ledger) is not FormalRuleLedger:
                    raise TypeError("formal rule ledger invalid type")
                if formal_ledger.owner_id != state.agent_id:
                    raise ValueError("formal rule ledger owner_id mismatch")
            ledger = getattr(state, "organization_concepts", None)
            if ledger is None:
                continue
            if type(ledger) is not OrganizationConceptLedger:
                raise TypeError("organization ledger invalid type")
            if ledger.owner_id != state.agent_id:
                raise ValueError("organization ledger owner_id mismatch")
            runtime = next(
                (item for item in self._runtimes if item.agent_id == state.agent_id),
                None,
            )
            mode = getattr(
                getattr(runtime, "_loop", None),
                "_organization_concept_mode",
                CognitionOrganizationMode.DISABLED,
            )
            operation_ledger = getattr(state, "organization_operations", None)
            if operation_ledger is not None:
                if type(operation_ledger) is not OrganizationOperationLedger:
                    raise TypeError("organization operation ledger invalid type")
                if operation_ledger.owner_id != state.agent_id:
                    raise ValueError("organization operation ledger owner_id mismatch")
            if mode is not CognitionOrganizationMode.DETERMINISTIC:
                raise ValueError("organization ledger for disabled owner")
        by_agent = {state.agent_id: state for state in checkpoint.runtime_states}
        if len(by_agent) != len(checkpoint.runtime_states):
            raise ValueError("duplicate runtime state owner")
        self._engine.restore_runtime_cursor(next_tick=checkpoint.engine_tick)
        for runtime in self._runtimes:
            runtime_state = by_agent.get(runtime.agent_id)
            if runtime_state is None:
                continue
            runtime.restore_runtime_checkpoint(runtime_state)
        self._ticks_committed = checkpoint.ticks_committed
        if self._cultural_boundary_sink is not None:
            self._cultural_missing_prefix_through = checkpoint.ticks_committed
            self._cultural_capture_last_boundary = checkpoint.ticks_committed
        self._finalized_tick_receipts = list(checkpoint.finalized_tick_receipts)
        self._finalized_tick_ids = {
            receipt.tick for receipt in self._finalized_tick_receipts
        }
        if len(self._finalized_tick_ids) != len(self._finalized_tick_receipts):
            raise ValueError("duplicate finalized tick receipts")
        self._goal_transition_receipts = list(checkpoint.goal_transition_receipts)
        self._cognition_counters = checkpoint.cognition_counters
        control = checkpoint.generational_control_state
        if self._config.generational_run is not None:
            if control is None:
                raise ValueError("generational checkpoint requires control state")
            if control.boundary_tick != checkpoint.ticks_committed:
                raise ValueError("generational control boundary mismatch")
            if control.finished_result is not None and control.terminal_receipt is None:
                raise ValueError(
                    "finished generational control requires terminal receipt"
                )
            if control.progress is not None and (
                control.progress.boundary_tick != checkpoint.ticks_committed
            ):
                raise ValueError("generational progress boundary mismatch")
            self._terminal_receipt = control.terminal_receipt
            self._stop_evidence = control.stop_evidence
            self._attempt_receipts = list(control.attempt_receipts)
            self._finished_result = control.finished_result
            self._generational_progress = control.progress
            self._population_accumulator = None
            self._generational_boundary_stage = control.boundary_stage
            from simulation.generational_control import CriterionDecision

            self._criterion_decisions = {
                (
                    item.boundary_tick,
                    item.criterion_id,
                    item.version,
                ): CriterionDecision(
                    matched=item.matched,
                    measurements=dict(item.measurements),
                )
                for item in control.criterion_decisions
            }
            self._published_boundaries = set(control.published_boundaries)
        elif control is not None:
            raise ValueError("legacy checkpoint forbids generational control state")
        if scheduler is not None:
            self._event_driven_wake_states = dict(scheduler.rows)
            self._event_driven_newly_bound = scheduler.newly_bound
        if routine_checkpoint is not None:
            self._routine_states = dict(routine_checkpoint.rows)
        self._started = True
        self._rebuild_active_ordinals()
        _LOG.info(
            "runner_rehydrated run_id=%s ticks_committed=%s runtime_count=%s",
            self._run_id.value,
            self._ticks_committed,
            len(checkpoint.runtime_states),
        )

    def classify_resume(
        self, *, pending_count: int, pending_tick: int | None
    ) -> RunnerResumePlan:
        """Classify resume mode from durable pending and engine cursors."""
        return classify_resume_mode(
            run_id=self._run_id,
            ticks_committed=self._ticks_committed,
            engine_tick=self._engine.tick.value,
            pending_count=pending_count,
            pending_tick=pending_tick,
        )

    async def run(self) -> SimulationRunnerResult:
        """Run until a closed stop reason is reached at a finalized boundary."""
        self._ensure_started()
        stop_reason: RunnerStopReasonCode | None = None
        while stop_reason is None:
            receipt = await self.run_tick()
            if receipt.status is RunnerAttemptStatus.ABORTED:
                stop_reason = (
                    receipt.stop_reason
                    if receipt.stop_reason is not None
                    else RunnerStopReasonCode.AUTHORITY_FAILURE
                )
                break
            stop_reason = receipt.stop_reason
            if (
                stop_reason is None
                and self._ticks_committed >= self._config.stop_policy.max_ticks
            ):
                stop_reason = RunnerStopReasonCode.MAX_TICKS
        assert stop_reason is not None
        return await self.finish_run(stop_reason)

    async def finish_run(
        self, stop_reason: RunnerStopReasonCode
    ) -> SimulationRunnerResult:
        """Finish one terminal run exactly once and cache the result."""
        if self._event_driven_attempt is not None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.FINALIZATION_RECOVERY_REQUIRED,
                stage="event_driven_finish",
            )
        if type(stop_reason) is not RunnerStopReasonCode:
            raise TypeError("stop_reason must be RunnerStopReasonCode")
        if self._finished_result is not None:
            if self._finished_result.stop_reason is not stop_reason:
                raise RunnerConstructionError(
                    RunnerConstructionErrorCode.INVALID_CONFIG,
                    stage="finish_run_conflict",
                )
            return self._finished_result
        if (
            self._terminal_receipt is not None
            and self._terminal_receipt.stop_reason is not stop_reason
        ):
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="finish_run_conflict",
            )
        if (
            self._config.generational_run is not None
            and self._generational_boundary_stage
            is GenerationalBoundaryStage.OWNER_FINALIZATION_PENDING
        ):
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="owner_finalization_pending",
            )
        projection = self.final_objective_projection()
        objective_hash = objective_projection_hash(projection)
        goal_receipts = self._evaluate_goals_at_boundary(
            tick=max(0, self._ticks_committed - 1) if self._ticks_committed else 0,
            run_ending=True,
            projection=projection,
        )
        self._goal_transition_receipts.extend(goal_receipts)
        await self._apply_objective_goal_receipts(goal_receipts)
        generational_progress: PopulationProgress | None = None
        stop_evidence: StopEvidence | None = None
        if self._config.generational_run is not None:
            generational_progress = self._generational_progress
            if generational_progress is None:
                generational_progress = build_population_progress(
                    lifecycle_records=self._engine.lifecycle_records,
                    detached_bodies=self._engine.detached_bodies(),
                    boundary_tick=self._ticks_committed,
                )
                self._generational_progress = generational_progress
            stop_evidence = self._stop_evidence
            if stop_evidence is None:
                last_result = self._engine.last_tick_result
                boundary = (
                    self._build_boundary_evidence(last_result)
                    if last_result is not None
                    and last_result.resulting_tick.value
                    == generational_progress.boundary_tick
                    else GenerationalBoundary(
                        progress=generational_progress,
                        objective_revision=self._engine.revision.value,
                        last_completed_tick=(
                            None
                            if generational_progress.boundary_tick == 0
                            else generational_progress.boundary_tick - 1
                        ),
                    )
                )
                is_failure = stop_reason in {
                    RunnerStopReasonCode.AUTHORITY_FAILURE,
                    RunnerStopReasonCode.COGNITION_FAILURE,
                    RunnerStopReasonCode.FINALIZATION_RECOVERY_REQUIRED,
                    RunnerStopReasonCode.EXPERIMENT_CRITERION_FAILURE,
                    RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE,
                }
                stop_evidence = StopEvidence(
                    boundary=boundary,
                    primary_condition_code=stop_reason.value,
                    criterion_evaluation_status=(
                        ExperimentCriterionEvaluationStatus.FAILED
                        if is_failure
                        else ExperimentCriterionEvaluationStatus.NOT_CONFIGURED
                    ),
                    failed_stage="runner" if is_failure else None,
                    failure_reason_code=(stop_reason.value if is_failure else None),
                )
                self._stop_evidence = stop_evidence
        audits = self.export_memory_dynamics_audits()
        consolidation_audits = self.export_offline_consolidation_audits()
        reflection_audits = self.export_reflection_audits()
        result = SimulationRunnerResult(
            run_id=self._run_id,
            ticks_committed=self._ticks_committed,
            stop_reason=stop_reason,
            attempt_receipts=tuple(self._attempt_receipts),
            finalized_tick_receipts=tuple(self._finalized_tick_receipts),
            goal_transition_receipts=tuple(self._goal_transition_receipts),
            cognition_counters=self._cognition_counters,
            final_objective_projection=projection,
            final_travel_network=tuple(
                self._engine._snapshot.world.state.travel_network
            ),
            final_infrastructure_assets=(
                ()
                if self._engine._snapshot.world.state.infrastructure is None
                else tuple(
                    sorted(
                        self._engine._snapshot.world.state.infrastructure.values(),
                        key=lambda asset: asset.asset_id.value,
                    )
                )
            ),
            objective_state_hash=objective_hash,
            memory_dynamics_audits=audits,
            offline_consolidation_audits=consolidation_audits,
            reflection_audits=reflection_audits,
            world_model_audits=self.export_world_model_audits(),
            mind_audits=self.export_mind_audits(),
            prospective_audits=self.export_prospective_audits(),
            counterfactual_audits=self.export_counterfactual_audits(),
            communication_intent_audits=self.export_communication_intent_audits(),
            cognitive_budget_audits=self.export_cognitive_budget_audits(),
            skill_audits=self.export_skill_audits(),
            teaching_audits=self.export_teaching_audits(),
            developmental_acquisition_audits=(
                self.export_developmental_acquisition_audits()
            ),
            mentorship_audits=self.export_mentorship_audits(),
            cultural_feature_audits=self.export_cultural_feature_audits(),
            practical_knowledge_audits=self.export_practical_knowledge_audits(),
            terminology_ledgers=self.export_terminology_ledgers(),
            symbolic_ledgers=self.export_symbolic_ledgers(),
            translation_ledgers=self.export_translation_ledgers(),
            social_norm_ledgers=self.export_social_norm_ledgers(),
            social_convention_ledgers=self.export_social_convention_ledgers(),
            possession_legitimacy_ledgers=(self.export_possession_legitimacy_ledgers()),
            institution_concept_ledgers=self.export_institution_concept_ledgers(),
            office_concept_ledgers=self.export_office_concept_ledgers(),
            collective_decision_ledgers=self.export_collective_decision_ledgers(),
            mediation_ledgers=self.export_mediation_ledgers(),
            institutional_memory_ledgers=self.export_institutional_memory_ledgers(),
            institutional_decay_ledgers=self.export_institutional_decay_ledgers(),
            organization_concept_ledgers=(self.export_organization_concept_ledgers()),
            organization_operation_ledgers=(
                self.export_organization_operation_ledgers()
            ),
            organization_agency_ledgers=(self.export_organization_agency_ledgers()),
            market_institution_ledgers=(self.export_market_institution_ledgers()),
            emergent_price_ledgers=(self.export_emergent_price_ledgers()),
            credit_relationship_ledgers=(self.export_credit_relationship_ledgers()),
            accounting_ledgers=self.export_accounting_ledgers(),
            formal_rule_ledgers=(self.export_formal_rule_ledgers()),
            experiment_ledgers=(self.export_experiment_ledgers()),
            replication_ledgers=(self.export_replication_ledgers()),
            scientific_model_ledgers=(self.export_scientific_model_ledgers()),
            competing_theory_ledgers=(self.export_competing_theory_ledgers()),
            dispute_ledgers=(self.export_dispute_ledgers()),
            evidence_ledgers=(self.export_evidence_ledgers()),
            representation_ledgers=(self.export_representation_ledgers()),
            diplomacy_ledgers=(self.export_diplomacy_ledgers()),
            organized_conflict_ledgers=(self.export_organized_conflict_ledgers()),
            border_ledgers=(self.export_border_ledgers()),
            migration_displacement_ledgers=(
                self.export_migration_displacement_ledgers()
            ),
            cultural_narrative_ledgers=self.export_cultural_narrative_ledgers(),
            initial_lifecycle_records=self.export_initial_lifecycle_records(),
            generational_progress=generational_progress,
            stop_evidence=stop_evidence,
        )
        mentorship_audit_count = len(result.mentorship_audits)
        cultural_audit_count = len(result.cultural_feature_audits)
        practical_knowledge_audit_count = len(result.practical_knowledge_audits)
        _LOG.info(
            "runner_finished run_id=%s ticks_committed=%s stop_reason=%s "
            "attempt_count=%s finalized_tick_count=%s goal_transition_count=%s "
            "objective_hash_prefix=%s memory_dynamics_audit_count=%s "
            "mentorship_audit_count=%s cultural_feature_audit_count=%s",
            self._run_id.value,
            self._ticks_committed,
            stop_reason.value,
            len(self._attempt_receipts),
            len(self._finalized_tick_receipts),
            len(self._goal_transition_receipts),
            objective_hash[:12],
            len(audits),
            mentorship_audit_count,
            cultural_audit_count,
        )
        if mentorship_audit_count:
            _LOG.info(
                "mentorship_audit_harvest run_id=%s audit_count=%s",
                self._run_id.value,
                mentorship_audit_count,
            )
        if practical_knowledge_audit_count:
            _LOG.info(
                "practical_knowledge_audit_harvest run_id=%s audit_count=%s",
                self._run_id.value,
                practical_knowledge_audit_count,
            )
        if cultural_audit_count:
            _LOG.info(
                "cultural_feature_audit_harvest run_id=%s audit_count=%s",
                self._run_id.value,
                cultural_audit_count,
            )
        self._finished_result = result
        return result

    def export_memory_dynamics_audits(self) -> tuple[object, ...]:
        """Harvest in-run V2 recall audits from scoped retrievers (IDs only)."""
        from agents.cognition.memory import ScopedMemoryRetriever
        from memory.models import RecallAuditRecord

        collected: list[RecallAuditRecord] = []
        for bundle in self._agents:
            retriever = bundle.memory_retriever
            if type(retriever) is not ScopedMemoryRetriever:
                continue
            for audit in retriever.export_audits():
                if type(audit) is not RecallAuditRecord:
                    raise TypeError("memory_dynamics_audits: invalid_item")
                collected.append(audit)
        _LOG.debug(
            "memory_dynamics_audit_export",
            extra={
                "runner": {
                    "run_id": self._run_id.value,
                    "audit_export_count": len(collected),
                }
            },
        )
        return tuple(collected)

    def export_counterfactual_audits(self) -> tuple[object, ...]:
        """Harvest counterfactual audits. Not part of result JSON."""
        from agents.cognition.counterfactual import CounterfactualAudit

        collected: list[CounterfactualAudit] = []
        for bundle in self._agents:
            runtime = bundle.runtime
            export = getattr(runtime, "export_counterfactual_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not CounterfactualAudit:
                    raise TypeError("counterfactual_audits: invalid_item")
                collected.append(audit)
                _LOG.debug(
                    "counterfactual_audit run_id=%s owner_id=%s tick=%s "
                    "scenario_count=%s regret_count=%s fallback_used=%s",
                    self._run_id.value,
                    audit.owner_id.value,
                    audit.tick,
                    audit.scenario_count,
                    audit.regret_count,
                    audit.fallback_used,
                )
        return tuple(collected)

    def export_prospective_audits(self) -> tuple[object, ...]:
        """Harvest prospective audits. Not part of result JSON."""
        from agents.cognition.prospective import ProspectiveAudit

        collected: list[ProspectiveAudit] = []
        for bundle in self._agents:
            runtime = bundle.runtime
            export = getattr(runtime, "export_prospective_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not ProspectiveAudit:
                    raise TypeError("prospective_audits: invalid_item")
                collected.append(audit)
                _LOG.debug(
                    "prospective_audit run_id=%s owner_id=%s tick=%s "
                    "expanded_count=%s pruned_count=%s timeout_hit=%s",
                    self._run_id.value,
                    audit.owner_id.value,
                    audit.tick,
                    audit.expanded_count,
                    audit.pruned_count,
                    audit.timeout_hit,
                )
        _LOG.debug(
            "prospective_audit run_id=%s audit_count=%s",
            self._run_id.value,
            len(collected),
        )
        return tuple(collected)

    def export_cognitive_budget_audits(self) -> tuple[object, ...]:
        """Harvest cognitive budget audits. Not part of result JSON."""
        from agents.cognition.budget import CognitiveBudgetAudit

        collected: list[CognitiveBudgetAudit] = []
        for bundle in self._agents:
            runtime = bundle.runtime
            export = getattr(runtime, "export_cognitive_budget_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not CognitiveBudgetAudit:
                    raise TypeError("cognitive_budget_audits: invalid_item")
                collected.append(audit)
                _LOG.debug(
                    "cognitive_budget_audit_exported run_id=%s agent_id=%s "
                    "tick=%s exhausted_count=%s",
                    self._run_id.value,
                    audit.owner_id.value,
                    audit.tick,
                    len(audit.exhausted_reasons),
                )
        return tuple(collected)

    def export_communication_intent_audits(self) -> tuple[object, ...]:
        """Harvest per-utterance strategy audits. Not part of result JSON."""
        from agents.cognition.communication_strategy import CommunicationIntentAudit

        collected: list[CommunicationIntentAudit] = []
        for bundle in self._agents:
            runtime = bundle.runtime
            export = getattr(runtime, "export_communication_intent_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not CommunicationIntentAudit:
                    raise TypeError("communication_intent_audits: invalid_item")
                collected.append(audit)
        _LOG.debug(
            "communication_intent_audit_export run_id=%s audit_count=%s",
            self._run_id.value,
            len(collected),
        )
        return tuple(collected)

    def export_developmental_acquisition_audits(self) -> tuple[object, ...]:
        """Harvest metadata-only developmental acquisition audits."""
        from agents.cognition.developmental_learning import (
            DevelopmentalAcquisitionAudit,
        )

        collected: list[DevelopmentalAcquisitionAudit] = []
        for runtime in self._runtimes:
            export = getattr(runtime, "export_developmental_acquisition_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not DevelopmentalAcquisitionAudit:
                    raise TypeError("developmental_acquisition_audits: invalid_item")
                collected.append(audit)
        _LOG.debug(
            "developmental_acquisition_audit_export run_id=%s audit_count=%s",
            self._run_id.value,
            len(collected),
        )
        return tuple(collected)

    def export_mentorship_audits(self) -> tuple[object, ...]:
        """Harvest metadata-only mentorship audits (not on result document schema)."""
        from agents.cognition.mentorship import MentorshipAudit

        collected: list[MentorshipAudit] = []
        for runtime in self._runtimes:
            export = getattr(runtime, "export_mentorship_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not MentorshipAudit:
                    raise TypeError("mentorship_audits: invalid_item")
                collected.append(audit)
        _LOG.info(
            "mentorship_audit_harvest audit_count=%s",
            len(collected),
        )
        return tuple(collected)

    def export_cultural_feature_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered cultural-feature inventories."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "cultural_features", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info("cultural_feature_ledger_export ledger_count=%s", len(ledgers))
        return tuple(ledgers)

    def export_practical_knowledge_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered practical-knowledge inventories."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "practical_knowledge", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info("practical_knowledge_ledger_export ledger_count=%s", len(ledgers))
        return tuple(ledgers)

    def export_cultural_feature_audits(self) -> tuple[object, ...]:
        """Harvest metadata-only cultural feature audits (not on result schema)."""
        from agents.cognition.cultural_features import CulturalFeatureAudit

        collected: list[CulturalFeatureAudit] = []
        for runtime in self._runtimes:
            export = getattr(runtime, "export_cultural_feature_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not CulturalFeatureAudit:
                    raise TypeError("cultural_feature_audits: invalid_item")
                collected.append(audit)
        _LOG.info(
            "cultural_feature_audit_harvest audit_count=%s",
            len(collected),
        )
        return tuple(collected)

    def export_practical_knowledge_audits(self) -> tuple[object, ...]:
        """Harvest metadata-only practical-knowledge audits (not on result schema)."""
        from agents.cognition.practical_knowledge import PracticalKnowledgeAudit

        collected: list[PracticalKnowledgeAudit] = []
        for runtime in self._runtimes:
            export = getattr(runtime, "export_practical_knowledge_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not PracticalKnowledgeAudit:
                    raise TypeError("practical_knowledge_audits: invalid_item")
                collected.append(audit)
        _LOG.info(
            "practical_knowledge_audit_harvest audit_count=%s",
            len(collected),
        )
        return tuple(collected)

    def export_terminology_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered naming ledgers. Disabled owners contribute nothing."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "semantic_naming", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info("runner_terminology_ledger_export ledger_count=%s", len(ledgers))
        return tuple(ledgers)

    def export_symbolic_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered symbolic ledgers. Disabled owners contribute nothing."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "symbolic_language", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info("runner_symbolic_ledger_export ledger_count=%s", len(ledgers))
        return tuple(ledgers)

    def export_translation_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered translation ledgers.

        Disabled owners contribute nothing.
        """
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "translation", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info("runner_translation_ledger_export ledger_count=%s", len(ledgers))
        return tuple(ledgers)

    def export_social_norm_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered social-norm ledgers. Disabled owners contribute none."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "social_norms", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info("runner_social_norm_ledger_export ledger_count=%s", len(ledgers))
        return tuple(ledgers)

    def export_social_convention_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered social-convention ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "social_conventions", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_social_convention_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_possession_legitimacy_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered possession-legitimacy ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "possession_legitimacy", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_possession_legitimacy_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_institution_concept_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered institution-concept ledgers.

        Disabled owners contribute nothing.
        """
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "institution_concepts", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_institution_concept_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_office_concept_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered office ledgers. Disabled owners contribute none."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "office_concepts", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_office_concept_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_organization_concept_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered organization concept ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "organization_concepts", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_organization_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_organization_operation_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered organization operation ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "organization_operations", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_organization_operation_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_organization_agency_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered organization collective-agency ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "organization_agency", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_organization_agency_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_formal_rule_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered formal-rule ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "formal_rules", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_formal_rule_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_experiment_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered experiment-hypothesis ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "experiment_ledger", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_experiment_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_replication_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered replication sidecars, including retired owners."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "replication_ledger", None)
            if ledger is None:
                record = getattr(runtime, "retired_record", None)
                retired_checkpoint = getattr(record, "runtime_checkpoint", None)
                ledger = getattr(retired_checkpoint, "replication_ledger", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_replication_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_measurement_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered measurement sidecars, including retired owners."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "measurement_ledger", None)
            if ledger is None:
                record = getattr(runtime, "retired_record", None)
                retired_checkpoint = getattr(record, "runtime_checkpoint", None)
                ledger = getattr(retired_checkpoint, "measurement_ledger", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_measurement_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_medical_belief_ledgers(self) -> object:
        """Export bounded owner medical-belief ledgers with availability state."""
        from agents.cognition.medical_beliefs import MedicalBeliefLedger
        from simulation.medical_beliefs_checkpoint import (
            MedicalBeliefLedgerExport,
        )

        registrations = sorted(
            self._engine.ordered_registrations,
            key=lambda item: item.agent_id.value,
        )
        expected = len(registrations)
        selected = registrations[:128]
        runtime_by_owner = {runtime.agent_id: runtime for runtime in self._runtimes}
        ledgers: list[MedicalBeliefLedger] = []
        unavailable: list[AgentId] = []
        enabled = self._config.medical_beliefs is not None
        for registration in selected:
            owner = registration.agent_id
            runtime = runtime_by_owner.get(owner)
            if runtime is None:
                unavailable.append(owner)
                continue
            ledger = runtime._loop.medical_belief_ledger_if_present()
            record = getattr(runtime, "retired_record", None)
            retired = record is not None
            if ledger is None:
                retired_checkpoint = getattr(record, "runtime_checkpoint", None)
                ledger = getattr(retired_checkpoint, "medical_belief_ledger", None)
            if ledger is None:
                loop_enabled = bool(
                    getattr(runtime._loop, "_medical_beliefs_enabled", False)
                )
                if enabled and loop_enabled and not retired:
                    # Intentional uninvoked owner: an initialized empty ledger.
                    ledger = MedicalBeliefLedger(
                        owner_id=owner,
                        observer_entity_id=registration.entity_id,
                    )
                else:
                    unavailable.append(owner)
                    continue
            if type(ledger) is MedicalBeliefLedger:
                ledgers.append(ledger)
            else:
                unavailable.append(owner)
        _LOG.info(
            "runner_medical_belief_ledger_export expected=%s exported=%s "
            "unavailable=%s truncated=%s",
            expected,
            len(ledgers),
            len(unavailable),
            expected > len(selected),
        )
        return MedicalBeliefLedgerExport(
            expected_count=expected,
            unavailable_owner_ids=tuple(unavailable),
            ledgers=tuple(ledgers),
        )

    def export_commons_governance_ledgers(self) -> object:
        """Export detached commons ledgers for finalized owners only.

        Research-only: not wired into API, observer, stop, or live decision paths.
        """
        from agents.cognition.commons_governance import CommonsLedger
        from simulation.commons_governance_checkpoint import (
            CommonsGovernanceLedgerExport,
        )

        registrations = sorted(
            self._engine.ordered_registrations,
            key=lambda item: item.agent_id.value,
        )
        expected = len(registrations)
        selected = registrations[:128]
        runtime_by_owner = {runtime.agent_id: runtime for runtime in self._runtimes}
        ledgers: list[CommonsLedger] = []
        unavailable: list[AgentId] = []
        for registration in selected:
            owner = registration.agent_id
            runtime = runtime_by_owner.get(owner)
            if runtime is None:
                unavailable.append(owner)
                continue
            ledger = runtime._loop.commons_governance_ledger_if_present()
            record = getattr(runtime, "retired_record", None)
            if ledger is None and record is not None:
                retired_checkpoint = getattr(record, "runtime_checkpoint", None)
                ledger = getattr(retired_checkpoint, "commons_governance_ledger", None)
            if type(ledger) is CommonsLedger:
                ledgers.append(ledger)
            else:
                unavailable.append(owner)
        _LOG.info(
            "runner_commons_governance_ledger_export expected=%s exported=%s "
            "unavailable=%s truncated=%s",
            expected,
            len(ledgers),
            len(unavailable),
            expected > len(selected),
        )
        return CommonsGovernanceLedgerExport(
            expected_count=expected,
            unavailable_owner_ids=tuple(unavailable),
            ledgers=tuple(ledgers),
        )

    def export_scientific_model_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered predictive sidecars, including retired owners."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "scientific_model_ledger", None)
            if ledger is None:
                record = getattr(runtime, "retired_record", None)
                retired_checkpoint = getattr(record, "runtime_checkpoint", None)
                ledger = getattr(retired_checkpoint, "scientific_model_ledger", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_scientific_model_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_competing_theory_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered competing-theory sidecars, including retired owners."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "competing_theory_ledger", None)
            if ledger is None:
                record = getattr(runtime, "retired_record", None)
                retired_checkpoint = getattr(record, "runtime_checkpoint", None)
                ledger = getattr(retired_checkpoint, "competing_theory_ledger", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_competing_theory_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_evidence_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered evidence ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "evidence", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "evidence_ledger_exported owners=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_representation_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered representation ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "representation", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "representation_ledger_exported owners=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_diplomacy_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered diplomacy ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "diplomacy", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "diplomacy_ledger_exported owners=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_organized_conflict_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered organized-conflict ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "organized_conflict", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "organized_conflict_ledger_exported owners=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_border_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered border ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "borders", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "border_ledger_exported owners=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_migration_displacement_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered migration-displacement ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "migration_displacement", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "migration_displacement_ledger_exported owners=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_market_institution_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered market institution ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "market_institutions", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "market_institution_ledger_exported owners=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_credit_relationship_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered credit relationship ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "credit_relationships", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info("credit_relationship_ledger_exported owners=%s", len(ledgers))
        return tuple(ledgers)

    def export_accounting_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered accounting ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "accounting_ledger", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info("accounting_ledger_exported owners=%s", len(ledgers))
        return tuple(ledgers)

    def export_emergent_price_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered emergent price ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "emergent_prices", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "emergent_price_ledger_exported owners=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_dispute_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered dispute ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "disputes", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "dispute_ledger_exported owners=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_institutional_decay_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered institutional-decay ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "institutional_decay", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_institutional_decay_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_institutional_memory_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered institutional-memory ledgers."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "institutional_memory", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_institutional_memory_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_collective_decision_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered collective-decision ledgers.

        Enabled owners contribute even when their ledger has no proposals;
        disabled owners contribute nothing.
        """
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "collective_decisions", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_collective_decision_ledger_export ledger_count=%s",
            len(ledgers),
        )
        return tuple(ledgers)

    def export_mediation_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered mediation ledgers, including empty enabled state."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            ledger = getattr(checkpoint, "mediation", None)
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info("runner_mediation_ledger_export ledger_count=%s", len(ledgers))
        return tuple(ledgers)

    def export_cultural_narrative_ledgers(self) -> tuple[object, ...]:
        """Export owner-ordered cultural narrative ledgers. Off owners skip."""
        ledgers: list[object] = []
        for runtime in self._runtimes:
            ledger = runtime.export_cultural_narratives()
            if ledger is None:
                continue
            ledgers.append(ledger)
        _LOG.info(
            "runner_cultural_narrative_ledger_export ledger_count=%s variant_count=%s",
            len(ledgers),
            sum(len(getattr(item, "variants", ())) for item in ledgers),
        )
        return tuple(ledgers)

    def export_initial_lifecycle_records(self) -> tuple[object, ...]:
        """Export the engine's authoritative lifecycle ledger in insertion order."""
        records = tuple(self._engine.lifecycle_records)
        _LOG.info("runner_lifecycle_record_export record_count=%s", len(records))
        return records

    def export_skill_audits(self) -> tuple[SkillAudit, ...]:
        """Harvest objective and subjective skill rows. Not part of result JSON."""
        from world.skill_contracts import SkillDomain

        ledger = self._engine._skill_ledger
        if ledger is None:
            return ()
        tick = self._engine.tick.value
        agent_for = {agent.entity_id: agent.agent_id for agent in self._config.agents}
        rows: list[SkillAudit] = []
        for entity_id in ledger.entity_ids():
            agent_id = agent_for.get(entity_id)
            if agent_id is None:
                continue
            for domain in SkillDomain:
                rows.append(
                    SkillAudit(
                        agent_id=agent_id,
                        side=SkillAuditSide.OBJECTIVE,
                        domain=domain.value,
                        level=ledger.level(entity_id, domain),
                        tick=tick,
                    )
                )
        for runtime in self._runtimes:
            checkpoint = runtime.export_runtime_checkpoint()
            model = getattr(checkpoint, "competence_model", None)
            if model is None:
                continue
            owner = getattr(model, "owner_id", None)
            if not isinstance(owner, AgentId):
                raise TypeError("competence_model owner_id must be AgentId")
            beliefs = getattr(model, "beliefs", ())
            for belief in beliefs:
                domain = belief.domain.value
                rows.append(
                    SkillAudit(
                        agent_id=owner,
                        side=SkillAuditSide.SUBJECTIVE,
                        domain=domain,
                        level=belief.believed_level,
                        tick=tick,
                    )
                )
        return tuple(rows)

    def export_teaching_audits(self) -> tuple[TeachingAudit, ...]:
        """Harvest advice, belief, and objective teaching rows.

        Objective rows copy the skill audit's agent id. The ledger stays in the
        engine. Disabled teaching returns no rows.
        """
        from agents.cognition.competence import CompetenceDomain

        participants = {
            agent.agent_id
            for agent in self._config.agents
            if agent.cognition.teaching_interaction_mode
            is TeachingInteractionMode.DETERMINISTIC
        }
        if not participants:
            return ()
        tick = self._engine.tick.value
        rows: list[TeachingAudit] = []
        for runtime in self._runtimes:
            if runtime.agent_id not in participants:
                continue
            checkpoint = runtime.export_runtime_checkpoint()
            advice = getattr(checkpoint, "declarative_advice", None)
            if advice is not None and getattr(advice, "owner_id", None) == (
                runtime.agent_id
            ):
                for record in advice.rows:
                    rows.append(
                        TeachingAudit(
                            agent_id=runtime.agent_id,
                            store=TeachingAuditStore.ADVICE,
                            token=record.act.value,
                            band_or_level=record.band.value,
                            tick=record.delivery_tick,
                            domain=record.domain.value,
                            source_agent_id=record.source_agent_id,
                        )
                    )
            model = getattr(checkpoint, "competence_model", None)
            if model is None or getattr(model, "owner_id", None) != runtime.agent_id:
                continue
            for domain in CompetenceDomain:
                belief = model.belief_for(domain)
                level = round(belief.believed_level / 1e-6) * 1e-6
                rows.append(
                    TeachingAudit(
                        agent_id=runtime.agent_id,
                        store=TeachingAuditStore.BELIEF,
                        token=domain.value,
                        band_or_level=format(level, ".6f"),
                        tick=tick,
                        domain=domain.value,
                    )
                )
        for skill_row in self.export_skill_audits():
            if skill_row.side is not SkillAuditSide.OBJECTIVE:
                continue
            if skill_row.agent_id not in participants:
                continue
            level = round(skill_row.level / 1e-6) * 1e-6
            rows.append(
                TeachingAudit(
                    agent_id=skill_row.agent_id,
                    store=TeachingAuditStore.OBJECTIVE,
                    token=skill_row.domain,
                    band_or_level=format(level, ".6f"),
                    tick=skill_row.tick,
                    domain=skill_row.domain,
                )
            )
        for row in rows:
            _LOG.debug(
                "teaching_audit agent_id=%s store=%s domain=%s tick=%s",
                row.agent_id.value,
                row.store.value,
                row.domain,
                row.tick,
            )
        return tuple(rows)

    def export_world_model_audits(self) -> tuple[object, ...]:
        """Harvest causal world-model audits. Not part of result JSON."""
        from agents.cognition.world_model import WorldModelAudit

        collected: list[WorldModelAudit] = []
        for bundle in self._agents:
            runtime = bundle.runtime
            export = getattr(runtime, "export_world_model_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not WorldModelAudit:
                    raise TypeError("world_model_audits: invalid_item")
                collected.append(audit)
        _LOG.debug(
            "world_model_audit_export run_id=%s audit_count=%s",
            self._run_id.value,
            len(collected),
        )
        return tuple(collected)

    def export_mind_audits(self) -> tuple[object, ...]:
        """Harvest theory-of-mind audits. Not part of result JSON."""
        from agents.cognition.theory_of_mind import MindAudit

        collected: list[MindAudit] = []
        for bundle in self._agents:
            runtime = bundle.runtime
            export = getattr(runtime, "export_mind_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not MindAudit:
                    raise TypeError("mind_audits: invalid_item")
                collected.append(audit)
        _LOG.debug(
            "mind_audit_export run_id=%s audit_count=%s",
            self._run_id.value,
            len(collected),
        )
        return tuple(collected)

    def export_offline_consolidation_audits(self) -> tuple[object, ...]:
        """Harvest applied sleep-consolidation audits. Not part of result JSON."""
        from memory.models import OfflineConsolidationAudit

        collected: list[OfflineConsolidationAudit] = []
        for bundle in self._agents:
            runtime = bundle.runtime
            export = getattr(runtime, "export_offline_consolidation_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not OfflineConsolidationAudit:
                    raise TypeError("offline_consolidation_audits: invalid_item")
                collected.append(audit)
        _LOG.debug(
            "offline_consolidation_audit_export run_id=%s audit_count=%s",
            self._run_id.value,
            len(collected),
        )
        return tuple(collected)

    def export_reflection_audits(self) -> tuple[object, ...]:
        """Harvest applied reflection audits. Not part of result JSON."""
        from agents.cognition.reflection import ReflectionAudit

        collected: list[ReflectionAudit] = []
        for bundle in self._agents:
            runtime = bundle.runtime
            export = getattr(runtime, "export_reflection_audits", None)
            if export is None:
                continue
            for audit in export():
                if type(audit) is not ReflectionAudit:
                    raise TypeError("reflection_audits: invalid_item")
                collected.append(audit)
        _LOG.debug(
            "reflection_audit_export run_id=%s audit_count=%s",
            self._run_id.value,
            len(collected),
        )
        return tuple(collected)

    def final_objective_projection(self) -> DetachedObjectiveProjection:
        """Detached final objective projection without private engine access."""
        return build_detached_objective_projection(
            tick=self._engine.tick.value,
            revision=self._engine.revision.value,
            bodies=self._engine.detached_bodies(),
        )

    async def _record_finalized_tick(
        self,
        tick_result: TickResult,
        *,
        pendings: tuple[PendingRuntimeFinalization, ...],
    ) -> None:
        projection = build_detached_objective_projection(
            tick=tick_result.resulting_tick.value,
            revision=tick_result.resulting_revision.value,
            bodies=self._engine.detached_bodies(),
        )
        state_hash = objective_projection_hash(projection)
        receipt = FinalizedTickReceipt(
            tick=tick_result.tick.value,
            resulting_tick=tick_result.resulting_tick.value,
            base_revision=tick_result.base_revision.value,
            resulting_revision=tick_result.resulting_revision.value,
            resolutions=tuple(
                detach_action_resolution_evidence(item)
                for item in tick_result.resolutions
            ),
            objective_state_hash=state_hash,
            event_count=len(tick_result.events),
        )
        if receipt.tick in self._finalized_tick_ids:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="duplicate_finalized_tick",
            )
        self._finalized_tick_ids.add(receipt.tick)
        self._finalized_tick_receipts.append(receipt)
        cognition_invocations = self._cognition_counters.cognition_invocations
        imagination_evaluations = self._cognition_counters.imagination_evaluations
        imagined_future_count = self._cognition_counters.imagined_future_count
        for pending in pendings:
            cognition_invocations += 1
            if pending.has_futures_boundary:
                imagination_evaluations += 1
            else:
                for record in pending.loop_result.boundary_records:
                    if record.component_kind is ComponentKind.FUTURES:
                        imagination_evaluations += 1
                        break
            # Imagined futures are not exposed on CognitiveLoopResult; count
            # FUTURES stage completions only (never GoalEffect as outcomes).
        self._cognition_counters = CognitionCounters(
            cognition_invocations=cognition_invocations,
            imagination_evaluations=imagination_evaluations,
            imagined_future_count=imagined_future_count,
        )
        mid_receipts = self._evaluate_goals_at_boundary(
            tick=tick_result.tick.value,
            run_ending=False,
            projection=projection,
        )
        self._goal_transition_receipts.extend(mid_receipts)
        await self._apply_objective_goal_receipts(mid_receipts)
        _LOG.debug(
            "finalized_tick_receipt run_id=%s tick=%s resolution_count=%s "
            "event_count=%s objective_hash_prefix=%s cognition_invocations=%s",
            self._run_id.value,
            receipt.tick,
            len(receipt.resolutions),
            receipt.event_count,
            state_hash[:12],
            cognition_invocations,
        )

    async def _apply_objective_goal_receipts(
        self,
        receipts: tuple[GoalTransitionReceipt, ...],
    ) -> None:
        """Mutate live Agent.goals from objective receipts and publish revisions."""
        if not receipts:
            return
        by_owner: dict[AgentId, list[GoalTransitionReceipt]] = {}
        for item in receipts:
            by_owner.setdefault(item.owner_id, []).append(item)
        for owner_id, owned in by_owner.items():
            runtime = self._runtimes_by_agent(owner_id)
            applied = runtime.apply_goal_status_transitions(owned)
            await runtime.publish_goal_revisions(applied)

    def _evaluate_goals_at_boundary(
        self,
        *,
        tick: int,
        run_ending: bool,
        projection: DetachedObjectiveProjection,
    ) -> tuple[GoalTransitionReceipt, ...]:
        goals: list[Goal] = []
        completed_ids = {item.goal_id for item in self._goal_transition_receipts}
        for runtime in self._runtimes:
            for goal in runtime.agent.goals:
                if goal.goal_id in completed_ids:
                    continue
                # ACTIVE for normal evaluation; FAILED/SUSPENDED remain eligible
                # so same-tick objective COMPLETED can overwrite subjective status.
                if goal.status is GoalStatus.ACTIVE or goal.status in (
                    GoalStatus.FAILED,
                    GoalStatus.SUSPENDED,
                ):
                    goals.append(goal)
        owner_entity_ids = {
            agent.agent_id.value: agent.entity_id.value for agent in self._config.agents
        }
        evidence = GoalEvaluationEvidence(
            tick=tick,
            run_ending=run_ending,
            owner_entity_ids=owner_entity_ids,
            bodies=projection.bodies,
        )
        return evaluate_goals_after_finalization(tuple(goals), evidence)

    def _refresh_generational_progress(self, tick_result: TickResult) -> None:
        if self._config.generational_run is None:
            return
        records = self._engine.lifecycle_records
        if self._population_accumulator is None:
            self._population_accumulator = PopulationProgressAccumulator.bootstrap(
                lifecycle_records=records,
                detached_bodies=self._engine.detached_bodies(),
                boundary_tick=self._ticks_committed,
            )
            progress = self._population_accumulator.snapshot(
                boundary_tick=self._ticks_committed
            )
        else:
            from world.events import Died

            died_body_ids = tuple(
                record.event.details.body_id.value
                for record in tick_result.events
                if type(record.event.details) is Died
            )
            progress = self._population_accumulator.apply_boundary(
                boundary_tick=self._ticks_committed,
                lifecycle_records=records,
                died_body_ids=died_body_ids,
            )
        self._generational_progress = progress
        _LOG.debug(
            "runner_generational_progress run_id=%s boundary_tick=%s "
            "living=%s admitted=%s deaths=%s max_generation=%s",
            self._run_id.value,
            progress.boundary_tick,
            progress.living_population,
            progress.total_admitted,
            progress.total_deaths,
            progress.max_generation_index_seen,
        )
        del tick_result

    def _build_boundary_evidence(self, tick_result: TickResult) -> GenerationalBoundary:
        progress = self._generational_progress
        if progress is None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="missing_generational_progress",
            )
        facts = tuple(
            BoundaryEventFact(
                event_id=record.event.event_id.value,
                kind=str(record.event.details.kind),
                tick=record.event.tick,
                actor_id=(
                    None
                    if record.event.actor_id is None
                    else record.event.actor_id.value
                ),
                target_id=(
                    None
                    if record.event.target_id is None
                    else record.event.target_id.value
                ),
            )
            for record in tick_result.events
        )
        return GenerationalBoundary(
            progress=progress,
            objective_revision=self._engine.revision.value,
            last_completed_tick=(
                None if progress.boundary_tick == 0 else progress.boundary_tick - 1
            ),
            event_facts=facts,
        )

    def _safe_boundary(self) -> GenerationalBoundary | None:
        progress = self._generational_progress
        last_result = self._engine.last_tick_result
        if progress is None or last_result is None:
            return None
        return self._build_boundary_evidence(last_result)

    async def _publish_boundary(
        self,
        boundary: GenerationalBoundary | None,
        evidence: StopEvidence | None,
    ) -> StopEvidence | None:
        if self._boundary_observer is None or boundary is None:
            return evidence
        tick = boundary.progress.boundary_tick
        if tick in self._published_boundaries:
            _LOG.debug(
                "runner_boundary_publication_cached run_id=%s boundary=%s",
                self._run_id.value,
                tick,
            )
            return evidence
        try:
            await self._boundary_observer.observe(boundary, evidence)  # type: ignore[attr-defined]
        except Exception as exc:
            _LOG.error(
                "runner_boundary_publication_failed run_id=%s boundary=%s "
                "error_type=%s reason_code=historical_artifact_failure",
                self._run_id.value,
                tick,
                type(exc).__name__,
            )
            codes = () if evidence is None else tuple(evidence.matched_condition_codes)
            codes = (*codes, RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE.value)
            from simulation.runner_models import (
                RunnerStopReasonCode as _StopCode,
            )
            from simulation.runner_models import (
                order_matched_stop_reasons,
            )

            ordered = order_matched_stop_reasons(
                tuple(_StopCode(code) for code in codes)
            )
            return StopEvidence(
                boundary=boundary,
                matched_condition_codes=codes,
                primary_condition_code=ordered[0].value,
                matched_criteria=(
                    () if evidence is None else evidence.matched_criteria
                ),
                criterion_evaluation_status=(
                    ExperimentCriterionEvaluationStatus.FAILED
                ),
                failed_stage="boundary_observer",
                failure_reason_code=(
                    RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE.value
                ),
                measurements=({} if evidence is None else dict(evidence.measurements)),
            )
        self._published_boundaries.add(tick)
        _LOG.debug(
            "runner_boundary_published run_id=%s boundary=%s stop=%s",
            self._run_id.value,
            tick,
            evidence is not None,
        )
        return evidence

    async def _evaluate_stop(self) -> RunnerStopReasonCode | None:
        injected = self._injected_stop and self._config.stop_policy.allow_injected_stop
        if injected and self._config.generational_run is None:
            return RunnerStopReasonCode.INJECTED_STOP
        generational = self._config.generational_run
        if generational is None:
            if self._ticks_committed >= self._config.stop_policy.max_ticks:
                return RunnerStopReasonCode.MAX_TICKS
            if self._config.stop_policy.stop_on_all_agents_terminal and all(
                runtime.status is AgentRuntimeStatus.TERMINAL
                for runtime in self._runtimes
            ):
                return RunnerStopReasonCode.ALL_AGENTS_TERMINAL
            return None
        progress = self._generational_progress
        if progress is None:
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.INVALID_CONFIG,
                stage="missing_generational_progress",
            )
        boundary = self._safe_boundary()
        matched = evaluate_generational_stops(
            generational,
            progress,
            ticks_committed=self._ticks_committed,
            max_ticks=self._config.stop_policy.max_ticks,
        )
        if injected:
            matched = (RunnerStopReasonCode.INJECTED_STOP, *matched)
        measurements = {
            "living_population": progress.living_population,
            "total_admitted": progress.total_admitted,
            "total_deaths": progress.total_deaths,
            "max_generation_index_seen": progress.max_generation_index_seen,
        }
        if matched:
            status = (
                ExperimentCriterionEvaluationStatus.SKIPPED_BUILTIN_STOP
                if self._criteria
                else ExperimentCriterionEvaluationStatus.NOT_CONFIGURED
            )
            self._criterion_status = status
            assert boundary is not None
            evidence = StopEvidence(
                boundary=boundary,
                matched_condition_codes=tuple(code.value for code in matched),
                primary_condition_code=matched[0].value,
                criterion_evaluation_status=status,
                measurements=measurements,
            )
            published = await self._publish_boundary(boundary, evidence)
            self._stop_evidence = published
            primary = matched[0]
            if published is not None and published.primary_condition_code == (
                RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE.value
            ):
                primary = RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE
            _LOG.info(
                "runner_generational_stop run_id=%s boundary_tick=%s "
                "primary=%s matched=%s living=%s max_generation=%s",
                self._run_id.value,
                progress.boundary_tick,
                primary.value,
                [code.value for code in matched],
                progress.living_population,
                progress.max_generation_index_seen,
            )
            return primary
        cadence = generational.criterion_cadence_ticks
        due = self._ticks_committed % cadence == 0
        if not self._criteria:
            self._criterion_status = ExperimentCriterionEvaluationStatus.NOT_CONFIGURED
            published = await self._publish_boundary(boundary, None)
            if published is not None:
                self._stop_evidence = published
                return RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE
            return None
        if not due:
            self._criterion_status = ExperimentCriterionEvaluationStatus.NOT_DUE
            published = await self._publish_boundary(boundary, None)
            if published is not None:
                self._stop_evidence = published
                return RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE
            return None
        matched_criteria: list[ExperimentCriterionIdentity] = []
        failed: Exception | None = None
        assert boundary is not None
        for criterion in self._criteria:
            criterion_key = (
                progress.boundary_tick,
                str(criterion.criterion_id),  # type: ignore[attr-defined]
                str(criterion.version),  # type: ignore[attr-defined]
            )
            cached_decision = self._criterion_decisions.get(criterion_key)
            try:
                decision = (
                    cached_decision
                    if cached_decision is not None
                    else await criterion.evaluate(boundary)  # type: ignore[attr-defined]
                )
                if cached_decision is None:
                    self._criterion_decisions[criterion_key] = decision
            except Exception as exc:
                failed = exc
                _LOG.error(
                    "runner_criterion_failed run_id=%s boundary=%s "
                    "criterion_id=%s version=%s error_type=%s",
                    self._run_id.value,
                    progress.boundary_tick,
                    getattr(criterion, "criterion_id", "-"),
                    getattr(criterion, "version", "-"),
                    type(exc).__name__,
                )
                break
            _LOG.debug(
                "runner_criterion_evaluated run_id=%s boundary=%s "
                "criterion_id=%s version=%s matched=%s",
                self._run_id.value,
                progress.boundary_tick,
                getattr(criterion, "criterion_id", "-"),
                getattr(criterion, "version", "-"),
                getattr(decision, "matched", None),
            )
            if getattr(decision, "matched", False) is True:
                matched_criteria.append(
                    ExperimentCriterionIdentity(
                        criterion_id=str(criterion.criterion_id),  # type: ignore[attr-defined]
                        version=str(criterion.version),  # type: ignore[attr-defined]
                    )
                )
        if failed is not None:
            self._criterion_status = ExperimentCriterionEvaluationStatus.FAILED
            codes = (RunnerStopReasonCode.EXPERIMENT_CRITERION_FAILURE.value,)
            evidence = StopEvidence(
                boundary=boundary,
                matched_condition_codes=codes,
                primary_condition_code=(
                    RunnerStopReasonCode.EXPERIMENT_CRITERION_FAILURE.value
                ),
                matched_criteria=tuple(matched_criteria),
                criterion_evaluation_status=(
                    ExperimentCriterionEvaluationStatus.FAILED
                ),
                failed_stage="criterion",
                failure_reason_code=(
                    RunnerStopReasonCode.EXPERIMENT_CRITERION_FAILURE.value
                ),
                measurements=measurements,
            )
            published = await self._publish_boundary(boundary, evidence)
            self._stop_evidence = published
            return RunnerStopReasonCode.EXPERIMENT_CRITERION_FAILURE
        self._criterion_status = ExperimentCriterionEvaluationStatus.EVALUATED
        if matched_criteria:
            evidence = StopEvidence(
                boundary=boundary,
                matched_condition_codes=(
                    RunnerStopReasonCode.EXPERIMENT_CRITERION.value,
                ),
                primary_condition_code=(
                    RunnerStopReasonCode.EXPERIMENT_CRITERION.value
                ),
                matched_criteria=tuple(matched_criteria),
                criterion_evaluation_status=(
                    ExperimentCriterionEvaluationStatus.EVALUATED
                ),
                measurements=measurements,
            )
            published = await self._publish_boundary(boundary, evidence)
            self._stop_evidence = published
            if published is not None and published.primary_condition_code == (
                RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE.value
            ):
                return RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE
            _LOG.info(
                "runner_generational_stop run_id=%s boundary_tick=%s "
                "primary=experiment_criterion criteria=%s",
                self._run_id.value,
                progress.boundary_tick,
                [item.identity for item in matched_criteria],
            )
            return RunnerStopReasonCode.EXPERIMENT_CRITERION
        published = await self._publish_boundary(boundary, None)
        if published is not None:
            self._stop_evidence = published
            return RunnerStopReasonCode.HISTORICAL_ARTIFACT_FAILURE
        return None

    def _runtimes_by_agent(self, agent_id: AgentId) -> AgentRuntime:
        for runtime in self._runtimes:
            if runtime.agent_id == agent_id:
                return runtime
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.OWNERSHIP,
            stage="runtime_lookup",
        )

    async def _sync_mid_run_population_entries(self) -> None:
        """Bind AgentBundles for engine admits and refresh translators.

        Per-tick ordinal is registration order including mid-run appends.
        New agents are eligible on the next observe tick.
        """
        if not self._engine.lifecycle_channel_active:
            return
        translator = self._engine.registration_translator
        for ordinal in self._active_ordinals:
            self._runtimes[ordinal].replace_translator(translator)
        known = {runtime.agent_id for runtime in self._runtimes}
        new_registrations = [
            registration
            for registration in self._engine.ordered_registrations
            if registration.agent_id not in known
        ]
        if not new_registrations:
            return
        from simulation.new_agent_initialization import (
            assert_blank_slate_subjective_state,
            default_new_agent_initialization_spec,
            species_defaults_for,
        )

        init_spec = self._config.new_agent_initialization
        if init_spec is None:
            init_spec = default_new_agent_initialization_spec()
        allow_provider = _llm_assisted_provider_bound(self._config.provider)
        scoring_policy = _default_scoring_policy()
        reconstruction_policy = _default_reconstruction_policy(
            allow_provider=allow_provider
        )
        reconstructor = _reconstructor_for(self._config.provider, self._provider)
        counterpart = _counterpart_resolver(translator)
        memory_run_id = MemoryRunId(self._run_id.value)
        cognition_trace_repository: CognitionTraceRepository = (
            select_cognition_trace_repository(
                enabled=self._config.cognition_trace.enabled,
                durable=self._factories.cognition_trace_repository,
            )
        )
        deps = self._factories
        agents = list(self._agents)
        runtimes = list(self._runtimes)
        previous_count = len(runtimes)
        for registration in new_registrations:
            pack = species_defaults_for(
                init_spec.species_defaults_id, agent_id=registration.agent_id
            )
            cognition = pack.cognition
            agent_spec = AgentRunnerSpec(
                agent_id=registration.agent_id,
                entity_id=registration.entity_id,
                cognition=cognition,
                name=registration.agent_id.value,
                initial_goals=(),
            )
            owner = agent_spec.agent_id
            scope = MemoryScope(run_id=memory_run_id, owner_id=owner)
            memory_service = deps.create_memory_service(
                scope, reconstructor=reconstructor
            )
            belief_service = deps.create_belief_service(scope)
            relationship_service = deps.create_relationship_service(owner)
            owner_bundle = deps.create_subjective_bundle(
                scope,
                memory_service=memory_service,
                belief_service=belief_service,
                relationship_service=relationship_service,
            )
            legacy_beliefs = BeliefStore(owner)
            loop_config = _cognition_config_for(
                agent_spec.cognition,
                mortality_mode=self._config.mortality_mode,
                capability_flags=self._config.capability_flags,
                generational_narratives=self._config.generational_narratives,
                organizations_enabled=(self._config.v4_capability_flags.organizations),
                formal_rules_enabled=(self._config.v4_capability_flags.formal_rules),
                science_enabled=(self._config.v4_capability_flags.science),
                legal_disputes_enabled=(
                    self._config.v4_capability_flags.legal_disputes
                ),
                diplomacy_enabled=(self._config.v4_capability_flags.diplomacy),
                organized_conflict_enabled=(
                    self._config.v4_capability_flags.organized_conflict
                ),
                supply_chains_active=(self._config.v4_capability_flags.supply_chains),
                markets_enabled=(self._config.v4_capability_flags.markets_credit),
                structured_commitments_active=(
                    self._config.structured_commitments is not None
                ),
                subjective_valuation_active=(
                    self._config.subjective_valuation is not None
                ),
                durable_records_active=(self._config.durable_records is not None),
                regional_migration_mode=(
                    None
                    if self._config.regions_migration is None
                    else self._config.regions_migration.cognition_mode.value
                ),
                multi_polity_migration_enabled=(
                    self._config.v3_capability_flags.multi_polity_migration
                ),
                routed_tasks=_routed_tasks_for(self._config),
            )
            memory_retriever = _memory_retriever_for(
                agent_spec.cognition.memory_mode,
                memory_service=memory_service,
                scoring_policy=scoring_policy,
                reconstruction_policy=reconstruction_policy,
                belief_reader=None,
                emotion_bias=(
                    loop_config.emotional_state_mode
                    is CognitionEmotionalStateMode.ENABLED
                ),
                destination_memory_limit=(
                    self._config.regions_migration.destination_memory_limit
                    if self._config.regions_migration is not None
                    and self._config.regions_migration.cognition_mode.value
                    == "deterministic"
                    else 0
                ),
                destination_hop_limit=(
                    1
                    if self._config.regions_migration is None
                    else self._config.regions_migration.destination_hop_limit
                ),
            )
            cognitive_loop = build_cognitive_loop(
                loop_config,
                memory=memory_retriever,
                routed_task_provider=self._provider,
                routed_tasks=_routed_tasks_for(self._config),
                regional_migration_cognition_mode=(
                    "disabled"
                    if self._config.regions_migration is None
                    else self._config.regions_migration.cognition_mode.value
                ),
                regional_migration_hop_limit=(
                    1
                    if self._config.regions_migration is None
                    else self._config.regions_migration.destination_hop_limit
                ),
                resolve_counterpart=counterpart,
                identity_history=owner_bundle.semantic_belief_reader.history,
                consolidation_selector=_consolidation_selector_for(
                    self._config.provider,
                    self._provider,
                    loop_config.consolidation_mode,
                ),
                reflection_selector=_reflection_selector_for(
                    self._config.provider,
                    self._provider,
                    loop_config.reflection_mode,
                ),
                **_channel_loop_kwargs(self._config),
            )
            agent = Agent(
                agent_id=owner,
                name=agent_spec.name if agent_spec.name is not None else owner.value,
                goals=agent_spec.initial_goals,
                drives=pack.drive_profile,
            )
            runtime = AgentRuntime(
                agent=agent,
                translator=translator,
                cognitive_loop=cognitive_loop,
                memory_reader=owner_bundle.memory_reader,
                memory_writer=MemoryStore(owner),
                belief_reader=legacy_beliefs,
                belief_writer=legacy_beliefs,
                memory_service=memory_service,
                semantic_belief_reader=owner_bundle.semantic_belief_reader,
                relationship_reader=owner_bundle.relationship_reader,
                subjective_state=owner_bundle.commit_service,
                run_id=self._run_id,
                cognition_trace_repository=cognition_trace_repository,
                cognition_trace_spec=self._config.cognition_trace,
                scientific_evidence=deps.scientific_evidence,
                replay_integrity_guard=self._replay_integrity_guard,
                routed_trace_enabled=self._config.model_routing is not None,
            )
            if self._started and runtime.status is AgentRuntimeStatus.CREATED:
                runtime.start()
            mark_admit = getattr(
                cognitive_loop, "mark_developmental_mid_run_admit", None
            )
            if callable(mark_admit):
                mark_admit()
            assert_blank_slate_subjective_state(
                owner, _blank_slate_counts(cognitive_loop)
            )
            bundle = _AgentBundle(
                runtime=runtime,
                bundle=owner_bundle,
                memory_service=memory_service,
                belief_service=belief_service,
                relationship_service=relationship_service,
                subjective_state=owner_bundle.commit_service,
                memory_retriever=memory_retriever,
            )
            agents.append(bundle)
            runtimes.append(runtime)
            _LOG.debug(
                "new_agent_bundle_constructed agent_id=%s ordinal=%s "
                "species_defaults_id=%s",
                owner.value,
                len(runtimes) - 1,
                init_spec.species_defaults_id,
            )
            _LOG.info(
                "runner_mid_run_agent_bound agent_id=%s body_id=%s "
                "registration_ordinal=%s",
                owner.value,
                registration.entity_id.value,
                len(runtimes) - 1,
            )
        self._agents = tuple(agents)
        self._runtimes = tuple(runtimes)
        self._active_ordinals.extend(range(previous_count, len(runtimes)))
        self._rebuild_active_ordinals()
        # Ordinal semantics: registration order including mid-run appends.
        assert [rt.agent_id for rt in self._runtimes] == [
            reg.agent_id for reg in self._engine.ordered_registrations
        ]

    async def _commit_tick(
        self,
        submissions: tuple[ActionSubmission, ...],
        *,
        scheduler_decision: SchedulerTickDecision | None = None,
    ) -> TickResult:
        """Commit through exactly one authority path; never fall back."""
        if self._durable is not None:
            if self._durable.fenced:
                raise RunnerConstructionError(
                    RunnerConstructionErrorCode.DURABLE_UNSUPPORTED,
                    stage="fenced",
                )
            checkpoint_id: SnapshotId | None = None
            policy = self._config.persistence.checkpoint
            next_committed = self._ticks_committed + 1
            if (
                policy.enabled
                and policy.cadence_ticks is not None
                and next_committed % policy.cadence_ticks == 0
            ):
                checkpoint_id = SnapshotId(
                    f"ckpt-{self._run_id.value}-t{next_committed}"
                )
                _LOG.debug(
                    "checkpoint_cadence_hit run_id=%s committed_ticks=%s "
                    "cadence_ticks=%s snapshot_id=%s",
                    self._run_id.value,
                    next_committed,
                    policy.cadence_ticks,
                    checkpoint_id.value,
                )
            await self._durable.resolve_tick(
                submissions,
                checkpoint_id=checkpoint_id,
                scheduler_decision=scheduler_decision,
            )
            if checkpoint_id is not None:
                _LOG.info(
                    "runner_checkpoint_committed run_id=%s committed_ticks=%s "
                    "snapshot_id=%s",
                    self._run_id.value,
                    next_committed,
                    checkpoint_id.value,
                )
                _LOG.debug(
                    "[persistence.snapshots] write_policy run_id=%s "
                    "cadence_ticks=%s snapshot_count=%s",
                    self._run_id.value,
                    policy.cadence_ticks,
                    next_committed // policy.cadence_ticks
                    if policy.cadence_ticks
                    else 0,
                )
            result = self._engine.last_tick_result
            if result is None:
                raise RunnerConstructionError(
                    RunnerConstructionErrorCode.INVALID_CONFIG,
                    stage="missing_tick_result",
                )
            return result
        return self._engine.resolve_tick(submissions)

    async def aclose(self) -> None:
        """Close owned providers. Idempotent."""
        if self._closed:
            return
        self._closed = True
        try:
            await self._provider.close()
            _LOG.debug(
                "runner_closed run_id=%s",
                self._run_id.value,
            )
        except Exception:
            _LOG.error(
                "runner_cleanup_failed code=%s",
                RunnerConstructionErrorCode.CLEANUP_FAILED.value,
            )
            raise RunnerConstructionError(
                RunnerConstructionErrorCode.CLEANUP_FAILED,
                stage="close",
            ) from None

    async def __aenter__(self) -> SimulationRunner:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()


def _memory_retriever_for(
    mode: MemoryMode,
    *,
    memory_service: MemoryService,
    scoring_policy: MemoryScoringPolicy,
    reconstruction_policy: MemoryReconstructionPolicy | None = None,
    belief_reader: object | None = None,
    emotion_bias: bool = False,
    destination_memory_limit: int = 0,
    destination_hop_limit: int = 1,
) -> ReferenceMemoryRetriever | ScopedMemoryRetriever:
    from memory.models import default_memory_dynamics_policy

    if mode is MemoryMode.REFERENCE:
        _LOG.debug(
            "memory_retriever_constructed",
            extra={
                "runner": {
                    "memory_mode": mode.value,
                    "dynamics_policy_version": "none",
                    "emotion_bias": emotion_bias,
                }
            },
        )
        return ReferenceMemoryRetriever(
            memory_service,
            scoring_policy=scoring_policy,
            belief_reader=belief_reader,  # type: ignore[arg-type]
            emotion_bias=emotion_bias,
            destination_memory_limit=destination_memory_limit,
            destination_hop_limit=destination_hop_limit,
        )
    if mode is MemoryMode.RECONSTRUCTIVE:
        _LOG.debug(
            "memory_retriever_constructed",
            extra={
                "runner": {
                    "memory_mode": mode.value,
                    "dynamics_policy_version": "none",
                    "emotion_bias": emotion_bias,
                }
            },
        )
        return ScopedMemoryRetriever(
            memory_service,
            scoring_policy=scoring_policy,
            reconstruction_policy=reconstruction_policy,
            belief_reader=belief_reader,  # type: ignore[arg-type]
            emotion_bias=emotion_bias,
        )
    if mode is MemoryMode.RECONSTRUCTIVE_V2:
        dynamics = default_memory_dynamics_policy()
        _LOG.debug(
            "memory_retriever_constructed",
            extra={
                "runner": {
                    "memory_mode": mode.value,
                    "dynamics_policy_version": dynamics.version,
                    "emotion_bias": emotion_bias,
                }
            },
        )
        return ScopedMemoryRetriever(
            memory_service,
            scoring_policy=scoring_policy,
            reconstruction_policy=reconstruction_policy,
            belief_reader=belief_reader,  # type: ignore[arg-type]
            emotion_bias=emotion_bias,
            destination_memory_limit=destination_memory_limit,
            destination_hop_limit=destination_hop_limit,
            dynamics_policy=dynamics,
        )
    _LOG.error(
        "memory_retriever_unsupported_mode",
        extra={
            "runner": {
                "memory_mode": getattr(mode, "value", str(mode)),
                "stage": "memory_mode",
            }
        },
    )
    raise RunnerConstructionError(
        RunnerConstructionErrorCode.INVALID_CONFIG,
        stage="memory_mode",
    )


def _validate_registration_ownership(
    config: SimulationRunnerConfig,
    bootstrap: WorldBootstrap,
) -> None:
    expected = config.ordered_registrations()
    actual = tuple(bootstrap.registrations)
    if expected != actual:
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.OWNERSHIP,
            stage="registrations",
        )
    agent_ids = [item.agent_id for item in expected]
    entity_ids = [item.entity_id for item in expected]
    if len(set(agent_ids)) != len(agent_ids):
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.OWNERSHIP,
            stage="agent_ids",
        )
    if len(set(entity_ids)) != len(entity_ids):
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.OWNERSHIP,
            stage="entity_ids",
        )
    body_ids = {body.entity_id for body in bootstrap.bodies}
    if set(entity_ids) != body_ids:
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.OWNERSHIP,
            stage="bodies",
        )


async def _cleanup_created(
    closables: Sequence[AsyncCloseable],
    *,
    stage: str,
) -> None:
    for resource in reversed(tuple(closables)):
        try:
            await resource.close()
        except Exception:
            _LOG.error(
                "runner_cleanup_failed code=%s stage=%s",
                RunnerConstructionErrorCode.CLEANUP_FAILED.value,
                stage,
            )


def _construct_agent_bundle(
    *,
    config: SimulationRunnerConfig,
    agent_spec: AgentRunnerSpec,
    translator: RegistrationTranslator,
    provider: AsyncCloseable,
    deps: RunnerDependencyFactories,
    memory_run_id: MemoryRunId,
    run_id: RunId,
    cognition_trace_repository: CognitionTraceRepository,
    scoring_policy: MemoryScoringPolicy,
    reconstruction_policy: MemoryReconstructionPolicy,
    reconstructor: MemoryReconstructor,
    counterpart: object,
    name: str,
    drives: object,
    initial_goals: tuple[Goal, ...],
    mark_mid_run_admit: bool = False,
    replay_integrity_guard: object | None = None,
) -> _AgentBundle:
    """Build one owner bundle from immutable configuration and factories."""
    owner = agent_spec.agent_id
    scope = MemoryScope(run_id=memory_run_id, owner_id=owner)
    memory_service = deps.create_memory_service(scope, reconstructor=reconstructor)
    belief_service = deps.create_belief_service(scope)
    relationship_service = deps.create_relationship_service(owner)
    owner_bundle = deps.create_subjective_bundle(
        scope,
        memory_service=memory_service,
        belief_service=belief_service,
        relationship_service=relationship_service,
    )
    legacy_beliefs = BeliefStore(owner)
    loop_config = _cognition_config_for(
        agent_spec.cognition,
        mortality_mode=config.mortality_mode,
        capability_flags=config.capability_flags,
        generational_narratives=config.generational_narratives,
        organizations_enabled=config.v4_capability_flags.organizations,
        formal_rules_enabled=config.v4_capability_flags.formal_rules,
        legal_disputes_enabled=config.v4_capability_flags.legal_disputes,
        diplomacy_enabled=config.v4_capability_flags.diplomacy,
        organized_conflict_enabled=config.v4_capability_flags.organized_conflict,
        supply_chains_active=config.v4_capability_flags.supply_chains,
        markets_enabled=config.v4_capability_flags.markets_credit,
        structured_commitments_active=config.structured_commitments is not None,
        subjective_valuation_active=config.subjective_valuation is not None,
        durable_records_active=config.durable_records is not None,
        regional_migration_mode=(
            None
            if config.regions_migration is None
            else config.regions_migration.cognition_mode.value
        ),
        multi_polity_migration_enabled=(
            config.v3_capability_flags.multi_polity_migration
        ),
        routed_tasks=_routed_tasks_for(config),
    )
    memory_retriever = _memory_retriever_for(
        agent_spec.cognition.memory_mode,
        memory_service=memory_service,
        scoring_policy=scoring_policy,
        reconstruction_policy=reconstruction_policy,
        belief_reader=None,
        emotion_bias=(
            loop_config.emotional_state_mode is CognitionEmotionalStateMode.ENABLED
        ),
        destination_memory_limit=(
            config.regions_migration.destination_memory_limit
            if config.regions_migration is not None
            and config.regions_migration.cognition_mode.value == "deterministic"
            else 0
        ),
        destination_hop_limit=(
            1
            if config.regions_migration is None
            else config.regions_migration.destination_hop_limit
        ),
    )
    cognitive_loop = build_cognitive_loop(
        loop_config,
        memory=memory_retriever,
        routed_task_provider=provider,
        routed_tasks=_routed_tasks_for(config),
        regional_migration_cognition_mode=(
            "disabled"
            if config.regions_migration is None
            else config.regions_migration.cognition_mode.value
        ),
        regional_migration_hop_limit=(
            1
            if config.regions_migration is None
            else config.regions_migration.destination_hop_limit
        ),
        resolve_counterpart=counterpart,
        identity_history=owner_bundle.semantic_belief_reader.history,
        consolidation_selector=_consolidation_selector_for(
            config.provider,
            provider,
            loop_config.consolidation_mode,
        ),
        reflection_selector=_reflection_selector_for(
            config.provider,
            provider,
            loop_config.reflection_mode,
        ),
        **_channel_loop_kwargs(config),
    )
    agent = Agent(
        agent_id=owner,
        name=name,
        goals=initial_goals,
        drives=drives,  # type: ignore[arg-type]
    )
    runtime = AgentRuntime(
        agent=agent,
        translator=translator,
        cognitive_loop=cognitive_loop,
        memory_reader=owner_bundle.memory_reader,
        memory_writer=MemoryStore(owner),
        belief_reader=legacy_beliefs,
        belief_writer=legacy_beliefs,
        memory_service=memory_service,
        semantic_belief_reader=owner_bundle.semantic_belief_reader,
        relationship_reader=owner_bundle.relationship_reader,
        subjective_state=owner_bundle.commit_service,
        run_id=run_id,
        cognition_trace_repository=cognition_trace_repository,
        cognition_trace_spec=config.cognition_trace,
        scientific_evidence=deps.scientific_evidence,
        replay_integrity_guard=replay_integrity_guard,
        routed_trace_enabled=config.model_routing is not None,
    )
    if mark_mid_run_admit:
        mark_admit = getattr(cognitive_loop, "mark_developmental_mid_run_admit", None)
        if callable(mark_admit):
            mark_admit()
    return _AgentBundle(
        runtime=runtime,
        bundle=owner_bundle,
        memory_service=memory_service,
        belief_service=belief_service,
        relationship_service=relationship_service,
        subjective_state=owner_bundle.commit_service,
        memory_retriever=memory_retriever,
    )


def _bootstrap_snapshot(engine: WorldEngine) -> WorldSnapshot:
    """Build the tick-0 durable bootstrap checkpoint from a live engine."""
    return engine_snapshot(
        engine,
        snapshot_id=SnapshotId(f"bootstrap-{engine.run_id.value}"),
        next_tick=Tick(0),
    )


def engine_snapshot(
    engine: WorldEngine,
    *,
    snapshot_id: SnapshotId,
    next_tick: Tick,
    predecessor_commit_hash: CommitHash | None = None,
) -> WorldSnapshot:
    """Build a complete objective checkpoint from a live engine at any boundary."""
    if type(engine) is not WorldEngine:
        raise TypeError("_engine_snapshot requires WorldEngine")
    if type(snapshot_id) is not SnapshotId:
        raise TypeError("snapshot_id must be SnapshotId")
    if type(next_tick) is not Tick:
        raise TypeError("next_tick must be Tick")
    state = engine._snapshot.world.state
    schema_version, codec_version = checkpoint_schema_for_production(
        production_active=engine._production_catalog is not None,
        dynamics_active=engine._environmental_dynamics is not None,
        artifacts_active=engine._artifacts_enabled,
        lifecycle_active=engine.lifecycle_channel_active,
        new_agent_provenance_active=engine.new_agent_provenance_active,
        kinship_active=engine.kinship_channel_active,
        dependency_care_active=engine.dependency_care_channel_active,
        durable_records_active=engine.durable_records_channel_active,
        knowledge_repositories_active=engine.knowledge_repositories_channel_active,
        bounded_experimentation_active=engine.bounded_experimentation_active,
        possession_succession_active=engine.possession_succession_active,
        structured_commitments_active=engine.structured_commitments_active,
        subjective_valuation_active=engine.subjective_valuation_active,
        resource_exchange_profile_active=engine.resource_exchange_profile_active,
        collective_projects_active=engine.collective_projects_active,
        public_goods_active=engine._public_goods_active,
        regions_migration_active=state.regions_migration is not None,
        cultural_contact_active=engine.cultural_contact_active,
        infrastructure_networks_active=engine.infrastructure_networks_active,
        travel_network_active=engine.travel_network_active,
        measurement_active=bool(state.instrument_states),
        disease_active=engine._disease_mechanics is not None,
        ecological_feedback_active=engine._ecological_resources is not None,
        overexploitation_active=engine._overexploitation_active,
        disasters_active=engine._disasters is not None,
    )
    if codec_version == "v24":
        from dataclasses import replace as _dc_replace

        from simulation.disasters_checkpoint import build_v24_checkpoint_extensions
        from world.kinship import KinshipGraph

        kinship_graph = engine.kinship_graph
        kinship_edges = (
            kinship_graph.edges if type(kinship_graph) is KinshipGraph else ()
        )
        assert engine._environmental_dynamics is not None
        v24_rows = build_v24_checkpoint_extensions(
            state=state,
            lifecycle_records=tuple(engine.lifecycle_records),
            kinship_edges=kinship_edges,
            dependency_need_registers=tuple(engine._dependency_need_registers.values()),
            environmental_dynamics=engine._environmental_dynamics,
            disease_spec=engine._disease_mechanics,
            travel_network_active=engine.travel_network_active,
            infrastructure_networks_active=engine.infrastructure_networks_active,
            measurement_active=bool(state.instrument_states),
        )
        draft = WorldSnapshot(
            snapshot_id=snapshot_id,
            run_id=engine.run_id,
            world_id=engine.world_id,
            seed=engine._config.seed,
            config=engine._config,
            registrations=engine._registrations,
            locations=tuple(engine._snapshot.world.state.locations.values()),
            bodies=tuple(engine._snapshot.world.state.bodies.values()),
            items=tuple(engine._snapshot.world.state.items.values()),
            resources=tuple(engine._snapshot.world.state.resources.values()),
            weather=tuple(engine._snapshot.world.state.weather.values()),
            next_tick=next_tick,
            revision=engine.revision,
            event_schema_version=schema_version,
            projector_version="v2",
            persistence_codec_version=codec_version,
            derivation_version=engine._config.derivation_version or "v3",
            integrity_hash=PayloadHash("0" * 64),
            predecessor_commit_hash=predecessor_commit_hash,
            **v24_rows,
        )
        return _dc_replace(draft, integrity_hash=hash_snapshot(draft))
    if codec_version == "v27":
        from dataclasses import replace as _dc_replace

        from simulation.overexploitation_checkpoint import (
            build_v27_checkpoint_extensions,
        )
        from world.kinship import KinshipGraph

        kinship_graph = engine.kinship_graph
        kinship_edges = (
            kinship_graph.edges if type(kinship_graph) is KinshipGraph else ()
        )
        assert engine._environmental_dynamics is not None
        v27_rows = build_v27_checkpoint_extensions(
            state=state,
            lifecycle_records=tuple(engine.lifecycle_records),
            kinship_edges=kinship_edges,
            dependency_need_registers=tuple(engine._dependency_need_registers.values()),
            environmental_dynamics=engine._environmental_dynamics,
            disease_spec=engine._disease_mechanics,
            travel_network_active=engine.travel_network_active,
        )
        draft = WorldSnapshot(
            snapshot_id=snapshot_id,
            run_id=engine.run_id,
            world_id=engine.world_id,
            seed=engine._config.seed,
            config=engine._config,
            registrations=engine._registrations,
            locations=tuple(engine._snapshot.world.state.locations.values()),
            bodies=tuple(engine._snapshot.world.state.bodies.values()),
            items=tuple(engine._snapshot.world.state.items.values()),
            resources=tuple(engine._snapshot.world.state.resources.values()),
            weather=tuple(engine._snapshot.world.state.weather.values()),
            next_tick=next_tick,
            revision=engine.revision,
            event_schema_version=schema_version,
            projector_version=PROJECTOR_VERSION,
            persistence_codec_version=codec_version,
            derivation_version=engine._config.derivation_version
            or DERIVATION_VERSION_V3,
            integrity_hash=PayloadHash("a" * 64),
            predecessor_commit_hash=predecessor_commit_hash,
            **v27_rows,
        )
        return _dc_replace(draft, integrity_hash=hash_snapshot(draft))
    production_rows: SnapshotExtensions = {}
    if codec_version in {
        "v3",
        "v4",
        "v5",
        "v6",
        "v7",
        "v8",
        "v9",
        "v10",
        "v11",
        "v12",
        "v13",
        "v14",
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        production_rows = {
            "structures": tuple(state.structures.values()),
            "production_jobs": tuple(state.production_jobs.values()),
            "tool_marks": tuple(state.tool_marks.values()),
        }
    if codec_version in {
        "v4",
        "v5",
        "v6",
        "v7",
        "v8",
        "v9",
        "v10",
        "v11",
        "v12",
        "v13",
        "v14",
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        production_rows["active_hazards"] = tuple(state.active_hazards)
    if codec_version in {
        "v5",
        "v6",
        "v7",
        "v8",
        "v9",
        "v10",
        "v11",
        "v12",
        "v13",
        "v14",
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        production_rows["artifacts"] = tuple(state.artifacts.values())
    if codec_version in {
        "v6",
        "v7",
        "v8",
        "v9",
        "v10",
        "v11",
        "v12",
        "v13",
        "v14",
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        production_rows["lifecycle_records"] = tuple(engine.lifecycle_records)
    if codec_version in {
        "v8",
        "v9",
        "v10",
        "v11",
        "v12",
        "v13",
        "v14",
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        kinship_graph = engine.kinship_graph
        from world.kinship import KinshipGraph

        if type(kinship_graph) is KinshipGraph:
            production_rows["kinship_edges"] = kinship_graph.edges
    if codec_version in {
        "v9",
        "v10",
        "v11",
        "v12",
        "v13",
        "v14",
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        production_rows["dependency_need_registers"] = tuple(
            engine._dependency_need_registers.values()
        )
    if codec_version in {
        "v11",
        "v12",
        "v13",
        "v14",
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        production_rows["repositories"] = tuple(state.repositories.values())
    if codec_version in {
        "v13",
        "v14",
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        production_rows["corpse_custody_item_ids"] = tuple(
            sorted(state.corpse_custody_item_ids, key=lambda item: item.value)
        )
    if codec_version in {
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        production_rows["exchange_offers"] = tuple(state.exchange_offers)
    if codec_version in {
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v25",
        "v26",
    }:
        production_rows["collective_projects"] = tuple(
            state.collective_projects.values()
        )
    if codec_version in {"v19", "v20"} or (
        codec_version in {"v21", "v22", "v23", "v25", "v26"}
        and state.regions_migration is not None
    ):
        production_rows["regions_migration"] = state.regions_migration
        production_rows["journeys"] = (
            None if state.journeys is None else tuple(state.journeys.values())
        )
    if codec_version in {"v21", "v22", "v23", "v25", "v26"}:
        production_rows["infrastructure"] = (
            ()
            if state.infrastructure is None
            else tuple(
                sorted(
                    state.infrastructure.values(),
                    key=lambda asset: asset.asset_id.value,
                )
            )
        )
    if codec_version in {"v25", "v26"}:
        production_rows["travel_network"] = tuple(state.travel_network)
    if codec_version == "v26":
        production_rows["instrument_states"] = tuple(
            sorted(
                state.instrument_states.values(),
                key=lambda row: row.item_id.value,
            )
        )
        production_rows["measurement_references"] = tuple(
            sorted(
                state.measurement_references.values(),
                key=lambda row: row.item_id.value,
            )
        )
    if codec_version == "v22" or (
        codec_version == "v23" and engine._disease_mechanics is not None
    ):
        from simulation.disease_checkpoint import (
            DiseaseCheckpointRow,
            DiseaseCheckpointSection,
            policy_sha256_for_spec,
        )

        disease_spec = engine._disease_mechanics
        assert disease_spec is not None
        disease_rows = state.disease_state or {}
        production_rows["disease_mechanics"] = DiseaseCheckpointSection(
            rows=tuple(
                DiseaseCheckpointRow(
                    body_id=entity_id,
                    phase=row.phase.value,
                    due_tick=row.due_tick,
                    symptomatic=row.symptomatic,
                )
                for entity_id, row in sorted(
                    disease_rows.items(), key=lambda item: item[0].value
                )
            ),
            policy_sha256=policy_sha256_for_spec(disease_spec),
        )
        _LOG.debug(
            "[FIX] disease checkpoint section assembled codec=%s row_count=%s",
            codec_version,
            len(disease_rows),
        )
        if state.instrument_states:
            production_rows["instrument_states"] = tuple(
                sorted(
                    state.instrument_states.values(),
                    key=lambda row: row.item_id.value,
                )
            )
            production_rows["measurement_references"] = tuple(
                sorted(
                    state.measurement_references.values(),
                    key=lambda row: row.item_id.value,
                )
            )
    if codec_version == "v23":
        from simulation.ecological_resources_checkpoint import (
            checkpoint_section_from_rows,
        )

        assert engine._ecological_resources is not None
        assert state.ecological_resources is not None
        assert state.ecological_policy_digest is not None
        assert engine._environmental_dynamics is not None
        production_rows["ecological_resources"] = checkpoint_section_from_rows(
            policy_sha256=state.ecological_policy_digest,
            rows=tuple(
                (
                    row.resource_id,
                    row.minimum_capacity_tenths,
                    row.damage_tenths,
                )
                for row in state.ecological_resources.values()
            ),
        )
        production_rows["environmental_dynamics"] = engine._environmental_dynamics
    draft = WorldSnapshot(
        snapshot_id=snapshot_id,
        run_id=engine.run_id,
        world_id=engine.world_id,
        seed=engine._config.seed,
        config=engine._config,
        registrations=engine._registrations,
        locations=tuple(engine._snapshot.world.state.locations.values()),
        bodies=tuple(engine._snapshot.world.state.bodies.values()),
        items=tuple(engine._snapshot.world.state.items.values()),
        resources=tuple(engine._snapshot.world.state.resources.values()),
        weather=tuple(engine._snapshot.world.state.weather.values()),
        next_tick=next_tick,
        revision=engine.revision,
        event_schema_version=schema_version,
        projector_version=PROJECTOR_VERSION,
        persistence_codec_version=codec_version,
        derivation_version=engine._config.derivation_version or DERIVATION_VERSION_V3,
        integrity_hash=PayloadHash("a" * 64),
        predecessor_commit_hash=predecessor_commit_hash,
        **production_rows,
    )
    from dataclasses import replace as _dc_replace_final

    return _dc_replace_final(draft, integrity_hash=hash_snapshot(draft))


# Historical private alias retained for in-repository callers and tests.
_engine_snapshot = engine_snapshot


def _blank_slate_counts(cognitive_loop: object) -> BlankSlateStoreCounts:
    """Probe actual replication and measurement content, not zero defaults."""
    from simulation.new_agent_initialization import BlankSlateStoreCounts

    replication_probe = getattr(cognitive_loop, "replication_ledger_if_present", None)
    replication = replication_probe() if callable(replication_probe) else None
    replication_total = 0
    if replication is not None:
        for name in (
            "source_drafts",
            "designs",
            "attempts",
            "reports",
            "collaborations",
            "interpretations",
            "outbox",
            "receipts",
            "notices",
        ):
            replication_total += len(getattr(replication, name, ()))
    measurement_probe = getattr(cognitive_loop, "measurement_ledger_if_present", None)
    measurement = measurement_probe() if callable(measurement_probe) else None
    measurement_total = 0
    if measurement is not None:
        for name in (
            "evidence",
            "beliefs",
            "revisions",
            "receipts",
            "notices",
        ):
            measurement_total += len(getattr(measurement, name, ()))
    model_probe = getattr(cognitive_loop, "scientific_model_ledger_if_present", None)
    model_ledger = model_probe() if callable(model_probe) else None
    from agents.cognition.scientific_models import (
        scientific_model_content_count,
    )

    theory_probe = getattr(cognitive_loop, "competing_theory_ledger_if_present", None)
    theory_ledger = theory_probe() if callable(theory_probe) else None
    from agents.cognition.competing_theories import (
        competing_theory_content_count,
    )

    return BlankSlateStoreCounts(
        replication_ledger=replication_total,
        measurement_ledger=measurement_total,
        scientific_model_ledger=scientific_model_content_count(model_ledger),
        competing_theory_ledger=competing_theory_content_count(theory_ledger),
    )


def _pending_record_from_command(
    command: FinalizationCommand,
) -> PendingFinalizationRecord:
    """Persist the versioned finalization command (privacy-reviewed payload)."""
    return PendingFinalizationRecord(
        run_id=command.run_id,
        agent_id=command.agent_id.value,
        tick=command.tick,
        invocation_id=command.invocation_id,
        integrity_hash=command.integrity_hash,
        codec_version=command.codec_version,
        payload=finalization_command_to_mapping(command),
        status=PendingFinalizationStatus.PENDING,
    )


def _command_from_pending_record(
    record: PendingFinalizationRecord,
) -> FinalizationCommand:
    """Decode a durable pending row into a finalization command."""
    from simulation.persistence import PENDING_FINALIZATION_ACCEPTED_VERSIONS

    if record.codec_version == LEGACY_PENDING_FINALIZATION_CODEC_VERSION:
        _LOG.error(
            "runner_recovery_legacy run_id=%s invocation_id=%s codec_version=%s",
            record.run_id.value,
            record.invocation_id,
            record.codec_version,
        )
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.INVALID_CONFIG,
            stage="legacy_pending_finalization",
        )
    if record.codec_version not in PENDING_FINALIZATION_ACCEPTED_VERSIONS:
        _LOG.error(
            "runner_recovery_corrupt run_id=%s code=unsupported_codec "
            "invocation_id=%s codec_version=%s",
            record.run_id.value,
            record.invocation_id,
            record.codec_version,
        )
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.INVALID_CONFIG,
            stage="pending_codec",
        )
    command = decode_finalization_command(record.payload)
    assert type(command) is FinalizationCommand
    if (
        command.codec_version != record.codec_version
        or command.run_id != record.run_id
        or command.agent_id.value != record.agent_id
        or command.tick != record.tick
        or command.invocation_id != record.invocation_id
        or command.integrity_hash != record.integrity_hash
    ):
        _LOG.error(
            "runner_recovery_corrupt run_id=%s code=pending_identity "
            "invocation_id=%s codec_version=%s",
            record.run_id.value,
            record.invocation_id,
            record.codec_version,
        )
        raise RunnerConstructionError(
            RunnerConstructionErrorCode.INVALID_CONFIG,
            stage="pending_identity",
        )
    return command


def _pending_record(
    run_id: RunId, pending: PendingRuntimeFinalization
) -> PendingFinalizationRecord:
    """Compatibility wrapper: encode the full finalization command."""
    command = pending.to_finalization_command(run_id=run_id)
    assert type(command) is FinalizationCommand
    return _pending_record_from_command(command)
