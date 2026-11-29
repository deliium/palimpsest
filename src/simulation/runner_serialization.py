"""Strict canonical JSON codecs and fingerprints for runner configuration.

Codecs are log-free except for one compatibility WARNING when decoding the
legacy ``recording_policy=recorded`` alias. Errors expose only stable ``code``
and ``path`` metadata. Credentials, base URLs, prompts, and full seed-bearing
dumps never appear in exception messages.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:
    from simulation.new_agent_initialization import NewAgentInitializationSpec
    from world.production import (
        ProductionCatalog,
        ProductionInput,
        ProductionOutput,
        ProductionRecipe,
    )

from agents.cognition.fidelity import CognitiveFidelityLevel
from agents.models import AgentId, DriveKind, Goal
from llm.factory import ProviderAdapterKind
from llm.models import StructuredOutputMode
from llm.routing import (
    MODEL_ROUTING_POLICY_VERSION,
    CognitiveModelTask,
    ModelRoutingSpec,
)
from simulation.cognitive_lod import (
    MAX_COGNITIVE_LOD_OVERRIDES,
    MAX_COGNITIVE_LOD_SCHEDULE_SEGMENTS,
    MAX_COGNITIVE_LOD_TOTAL_TRANSITIONS,
    CognitiveLodOwnerSchedule,
    CognitiveLodSpec,
    CognitiveLodTransition,
)
from simulation.commons_governance_config import (
    CommonsGovernanceConfigError,
    decode_commons_governance,
    encode_commons_governance,
)
from simulation.disasters_config import (
    DisastersConfigError,
    decode_disasters,
    encode_disasters,
)
from simulation.disease_config import (
    DiseaseConfigError,
    decode_disease_mechanics,
    encode_disease_mechanics,
)
from simulation.ecological_resources_config import (
    EcologicalResourcesConfigError,
    decode_ecological_resources,
    encode_ecological_resources,
)
from simulation.event_driven_cognition import (
    EVENT_DRIVEN_COGNITION_BOUNDS,
    EventDrivenCognitionSpec,
)
from simulation.generational_serialization import (
    decode_generational_run,
    decode_population_progress,
    decode_stop_evidence,
    encode_generational_run,
    encode_population_progress,
    encode_stop_evidence,
)
from simulation.hierarchical_scheduler import HierarchicalSchedulerSpec
from simulation.measurement_config import (
    MeasurementConfigError,
    decode_measurement_instruments,
    encode_measurement_instruments,
)
from simulation.medical_beliefs_config import (
    MedicalBeliefsConfigError,
    decode_medical_beliefs,
    encode_medical_beliefs,
)
from simulation.models import StochasticIdentity
from simulation.overexploitation_config import (
    OverexploitationConfigError,
    decode_overexploitation,
    encode_overexploitation,
)
from simulation.routine_policy_config import RoutinePolicySpec
from simulation.runner_models import (
    _BOUNDED_EXPERIMENTATION_FORBIDDEN_ALIASES,
    _COLLECTIVE_PROJECTS_FORBIDDEN_ALIASES,
    _POSSESSION_SUCCESSION_FORBIDDEN_ALIASES,
    _PUBLIC_GOODS_FORBIDDEN_ALIASES,
    _RESOURCE_EXCHANGE_PROFILE_FORBIDDEN_ALIASES,
    _STRUCTURED_COMMITMENTS_FORBIDDEN_ALIASES,
    _SUBJECTIVE_VALUATION_FORBIDDEN_ALIASES,
    _TECHNIQUE_LIFECYCLE_FORBIDDEN_ALIASES,
    BOUNDED_EXPERIMENTATION_POLICY_ID,
    COGNITION_POLICY_VERSION,
    COMMONS_GOVERNANCE_ALLOWED_RUNNER_SCHEMA_VERSIONS,
    MORTALITY_POLICY_VERSION,
    OVEREXPLOITATION_ALLOWED_RUNNER_SCHEMA_VERSIONS,
    OVEREXPLOITATION_FAMILY_RUNNER_SCHEMA_VERSIONS,
    PROVIDER_SETTINGS_VERSION,
    RESULT_SCHEMA_VERSION,
    RESULT_SCHEMA_VERSION_V1,
    RESULT_SCHEMA_VERSION_V2,
    RESULT_SCHEMA_VERSION_V3,
    RUNNER_SCHEMA_VERSION_V1,
    RUNNER_SCHEMA_VERSION_V2,
    RUNNER_SCHEMA_VERSION_V3,
    RUNNER_SCHEMA_VERSION_V4,
    RUNNER_SCHEMA_VERSION_V5,
    RUNNER_SCHEMA_VERSION_V6,
    RUNNER_SCHEMA_VERSION_V7,
    RUNNER_SCHEMA_VERSION_V8,
    RUNNER_SCHEMA_VERSION_V9,
    RUNNER_SCHEMA_VERSION_V10,
    RUNNER_SCHEMA_VERSION_V11,
    RUNNER_SCHEMA_VERSION_V12,
    RUNNER_SCHEMA_VERSION_V13,
    RUNNER_SCHEMA_VERSION_V14,
    RUNNER_SCHEMA_VERSION_V15,
    RUNNER_SCHEMA_VERSION_V16,
    RUNNER_SCHEMA_VERSION_V17,
    RUNNER_SCHEMA_VERSION_V18,
    RUNNER_SCHEMA_VERSION_V19,
    RUNNER_SCHEMA_VERSION_V20,
    RUNNER_SCHEMA_VERSION_V21,
    RUNNER_SCHEMA_VERSION_V22,
    RUNNER_SCHEMA_VERSION_V23,
    RUNNER_SCHEMA_VERSION_V24,
    RUNNER_SCHEMA_VERSION_V25,
    RUNNER_SCHEMA_VERSION_V26,
    RUNNER_SCHEMA_VERSION_V27,
    RUNNER_SCHEMA_VERSION_V28,
    RUNNER_SCHEMA_VERSION_V29,
    RUNNER_SCHEMA_VERSION_V30,
    RUNNER_SCHEMA_VERSION_V31,
    RUNNER_SCHEMA_VERSION_V32,
    RUNNER_SCHEMA_VERSION_V33,
    RUNNER_SCHEMA_VERSION_V34,
    RUNNER_SCHEMA_VERSION_V35,
    RUNNER_SCHEMA_VERSION_V36,
    RUNNER_SCHEMA_VERSION_V37,
    RUNNER_SCHEMA_VERSION_V38,
    RUNNER_SCHEMA_VERSION_V39,
    RUNNER_SCHEMA_VERSION_V40,
    RUNNER_SCHEMA_VERSION_V41,
    RUNNER_SCHEMA_VERSION_V42,
    RUNNER_SCHEMA_VERSION_V43,
    RUNNER_SCHEMA_VERSION_V44,
    RUNNER_SCHEMA_VERSION_V45,
    RUNNER_SCHEMA_VERSION_V46,
    RUNNER_SCHEMA_VERSION_V47,
    RUNNER_SCHEMA_VERSION_V48,
    RUNNER_SCHEMA_VERSION_V49,
    RUNNER_SCHEMA_VERSION_V50,
    RUNNER_SCHEMA_VERSION_V51,
    RUNNER_SCHEMA_VERSION_V52,
    RUNNER_SCHEMA_VERSION_V53,
    RUNNER_SCHEMA_VERSION_V54,
    RUNNER_SCHEMA_VERSION_V55,
    RUNNER_SCHEMA_VERSION_V56,
    RUNNER_SCHEMA_VERSION_V57,
    RUNNER_SCHEMA_VERSION_V58,
    RUNNER_SCHEMA_VERSION_V59,
    RUNNER_SCHEMA_VERSION_V60,
    RUNNER_SCHEMA_VERSION_V61,
    RUNNER_SCHEMA_VERSION_V62,
    RUNNER_SCHEMA_VERSION_V63,
    RUNNER_SCHEMA_VERSION_V64,
    RUNNER_SCHEMA_VERSION_V65,
    RUNNER_SCHEMA_VERSION_V66,
    RUNNER_SCHEMA_VERSION_V67,
    RUNNER_SCHEMA_VERSION_V68,
    SUPPORTED_RESULT_SCHEMA_VERSIONS,
    SUPPORTED_RUNNER_SCHEMA_VERSIONS,
    SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS,
    V4_RUNNER_SCHEMA_VERSIONS,
    AgentCognitionSpec,
    AgentRunnerSpec,
    ArtifactInterpretationMode,
    BoundedExperimentationSpec,
    CognitionCounters,
    CognitionFailurePolicy,
    CognitionTraceDetail,
    CognitionTraceSpec,
    CognitiveBudgetLimits,
    CognitiveBudgetMode,
    CollectiveDecisionMode,
    CollectiveProjectsSpec,
    CommunicationStrategyMode,
    ConsolidationMode,
    CounterfactualMode,
    CulturalFeatureBiasPolicy,
    CulturalFeatureMutationPolicy,
    CulturalFeatureProvenanceSpec,
    CulturalFeatureRecombinationPolicy,
    CulturalFeatureUptakeCompose,
    CulturalNarrativeMode,
    DependencyCareSpec,
    DevelopmentalCognitiveBudgetCoupling,
    DevelopmentalLearningSpec,
    DriveOverrideSpec,
    DurableAnnotationPolicy,
    DurableCopyFidelityPolicy,
    DurableIntegrityPolicy,
    DurableLineagePolicy,
    DurableRecordsSpec,
    ExactReproducibilityMode,
    ExperimentAssignmentRef,
    ExperimentLaw,
    FinalizedTickReceipt,
    GenerationalNarrativesSpec,
    GroupFormationMode,
    HistoricalMemoryLayersSpec,
    ImaginationMode,
    InstitutionalDecayMode,
    InstitutionalMemoryMode,
    InstitutionConceptMode,
    KinshipSpec,
    KnowledgeGenealogyLineagePolicy,
    KnowledgeGenealogyMutationPolicy,
    KnowledgeGenealogyQueryPolicy,
    KnowledgeGenealogySpec,
    KnowledgeGenealogyUptakeCompose,
    KnowledgeRepositoriesSpec,
    KnowledgeRepositoryAccessPolicy,
    KnowledgeRepositoryCapacityPolicy,
    KnowledgeRepositoryIndexPolicy,
    KnowledgeRepositoryMaintenancePolicy,
    MediationMode,
    MemoryMode,
    MentorshipBondPolicy,
    MentorshipLineagePolicy,
    MentorshipPartnerBias,
    MentorshipSpec,
    MortalityMode,
    OfficeSuccessionMode,
    PopulationLifecycleSpec,
    PossessionSuccessionSpec,
    ProductionKnowledgeMode,
    ProspectiveImaginationMode,
    PublicGoodsSpec,
    RecordingPolicy,
    ReflectionMode,
    ReputationMode,
    ResourceExchangeProfileSpec,
    RunnerCheckpointPolicy,
    RunnerConfigDiagnostics,
    RunnerPersistenceSpec,
    RunnerProviderSettings,
    RunnerStopPolicy,
    SemanticNamingMode,
    SimulationRunnerConfig,
    SimulationRunnerResult,
    SimulationRunnerResultDocument,
    SkillLearningMode,
    SocialConventionMode,
    SocialNormMode,
    StructuredCommitmentsSpec,
    SubjectiveValuationSpec,
    SymbolicLanguageMode,
    TeachingInteractionMode,
    TechniqueLifecycleSpec,
    TechniqueMaterialAnchor,
    TerritorialClaimMode,
    TranslationMode,
    V2CapabilityFlags,
    V3CapabilityFlags,
    V4CapabilityFlags,
    WorldScenarioSpec,
    runner_config_diagnostics,
)
from simulation.serialization import (
    DomainSerializationError,
    _decode_agent_body,
    _decode_goal,
    _decode_item,
    _decode_location,
    _decode_physical_rules,
    _decode_resource,
    _decode_weather,
    _encode_agent_body,
    _encode_goal,
    _encode_item,
    _encode_location,
    _encode_physical_rules,
    _encode_resource,
    _encode_weather,
)
from world.contact import ContactMode, CulturalContactSpec
from world.environment import (
    EnvironmentalDynamicsSpec,
    HazardKind,
    HazardRule,
    Season,
    SeasonalYield,
    ShortageWindow,
    TemperatureBand,
)
from world.identifiers import EntityId, WorldId, WorldRevision
from world.models import physical_rules_fingerprint
from world.regions import (
    CognitionMode,
    LocationRegion,
    RegionDefinition,
    RegionsMigrationSpec,
    RouteSpec,
)
from world.values import ResourceKind, WeatherCondition

__all__ = [
    "RunnerSerializationError",
    "build_runner_diagnostics",
    "build_runner_result_document",
    "cognition_fingerprint",
    "decode_finalization_command",
    "decode_runner_config",
    "encode_finalization_command",
    "encode_runner_config",
    "encode_runner_result_document",
    "exact_trajectory_hash",
    "finalization_command_to_mapping",
    "objective_projection_hash",
    "provider_fingerprint",
    "replica_normalized_trajectory_hash",
    "runner_config_fingerprint",
    "runner_result_fingerprint",
    "scenario_fingerprint",
    "scheduler_schedule_fingerprint",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.runner_serialization")
_RECORDED_ALIAS_WARNED: bool = False


class RunnerSerializationError(ValueError):
    """Fail-closed runner codec error with stable metadata only."""

    def __init__(self, code: str, path: str) -> None:
        self.code = code
        self.path = path
        super().__init__(f"{code}:{path}")


def _canonical_dumps(value: object) -> bytes:
    text = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return text.encode("utf-8")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise RunnerSerializationError("duplicate_key", "$")
        result[key] = value
    return result


def _sha256_hex(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _require_keys(data: Mapping[str, Any], required: set[str], *, path: str) -> None:
    keys = set(data)
    if required - keys:
        raise RunnerSerializationError("missing_field", path)
    if keys - required:
        raise RunnerSerializationError("invalid_fields", path)


def _str_field(data: Mapping[str, Any], key: str, *, path: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise RunnerSerializationError("invalid_string", f"{path}.{key}")
    return value


def _bool_field(data: Mapping[str, Any], key: str, *, path: str) -> bool:
    value = data[key]
    if type(value) is not bool:
        raise RunnerSerializationError("invalid_bool", f"{path}.{key}")
    return value


def _nonneg_int_field(data: Mapping[str, Any], key: str, *, path: str) -> int:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise RunnerSerializationError("invalid_int", f"{path}.{key}")
    return value


def _positive_int_field(data: Mapping[str, Any], key: str, *, path: str) -> int:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise RunnerSerializationError("invalid_int", f"{path}.{key}")
    return value


def _required_float(data: Mapping[str, Any], key: str, *, path: str) -> float:
    if key not in data:
        raise RunnerSerializationError("invalid_fields", path)
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RunnerSerializationError("invalid_number", f"{path}.{key}")
    number = float(value)
    if number != number or number in {float("inf"), float("-inf")}:
        raise RunnerSerializationError("non_finite_number", f"{path}.{key}")
    return number


def _optional_float(data: Mapping[str, Any], key: str, *, path: str) -> float | None:
    if key not in data or data[key] is None:
        return None
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RunnerSerializationError("invalid_number", f"{path}.{key}")
    number = float(value)
    if number != number or number in {float("inf"), float("-inf")}:
        raise RunnerSerializationError("non_finite_number", f"{path}.{key}")
    return number


def _map_domain(exc: DomainSerializationError) -> RunnerSerializationError:
    code = exc.code
    if code == "non_finite_float":
        code = "non_finite_number"
    return RunnerSerializationError(code, exc.path)


def _raise_invalid_object(path: str) -> bool:
    raise RunnerSerializationError("invalid_object", path)


def _encode_drive_override(value: DriveOverrideSpec) -> dict[str, Any]:
    payload: dict[str, Any] = {"kind": value.kind.value}
    if value.baseline is not None:
        payload["baseline"] = value.baseline
    if value.sensitivity is not None:
        payload["sensitivity"] = value.sensitivity
    return payload


def _decode_drive_override(data: dict[str, Any], *, path: str) -> DriveOverrideSpec:
    allowed = {"kind", "baseline", "sensitivity"}
    if set(data) - allowed or "kind" not in data:
        raise RunnerSerializationError("invalid_fields", path)
    try:
        kind = DriveKind(_str_field(data, "kind", path=path))
    except ValueError as exc:
        raise RunnerSerializationError("invalid_enum", f"{path}.kind") from exc
    try:
        return DriveOverrideSpec(
            kind=kind,
            baseline=_optional_float(data, "baseline", path=path),
            sensitivity=_optional_float(data, "sensitivity", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


_COGNITION_KEYS_V4: Final[set[str]] = {
    "agent_id",
    "memory_mode",
    "imagination_mode",
    "drive_overrides",
    "policy_version",
}
_COGNITION_KEYS_V5: Final[set[str]] = {
    *_COGNITION_KEYS_V4,
    "consolidation_mode",
}
_COGNITION_KEYS_V6: Final[set[str]] = {
    *_COGNITION_KEYS_V5,
    "reflection_mode",
}
_COGNITION_KEYS_V7: Final[set[str]] = {
    *_COGNITION_KEYS_V6,
    "prospective_mode",
}
_COGNITION_KEYS_V8: Final[set[str]] = {
    *_COGNITION_KEYS_V7,
    "counterfactual_mode",
}
_COGNITION_KEYS_V9: Final[set[str]] = {
    *_COGNITION_KEYS_V8,
    "communication_strategy_mode",
}
_COGNITION_KEYS_V10: Final[set[str]] = {
    *_COGNITION_KEYS_V9,
    "reputation_mode",
}
_SKILL_RATE_KEYS: Final[tuple[str, ...]] = (
    "practice_rate",
    "success_rate",
    "failure_rate",
    "instruction_rate",
    "observation_rate",
    "probability_gain",
    "efficiency_gain",
    "belief_practice_rate",
    "belief_success_rate",
    "belief_failure_rate",
    "belief_instruction_rate",
    "belief_observation_rate",
    "belief_prior",
    "belief_action_weight",
)
_COGNITION_KEYS_V11: Final[set[str]] = {
    *_COGNITION_KEYS_V10,
    "skill_learning_mode",
    *_SKILL_RATE_KEYS,
}
_TEACHING_WEIGHT_KEYS: Final[tuple[str, ...]] = (
    "demonstration_rate",
    "practice_together_rate",
    "offer_window",
    "belief_explain_rate",
    "explain_low_below",
    "explain_high_at",
    "teaching_response_weight",
)
_COGNITION_KEYS_V12: Final[set[str]] = {
    *_COGNITION_KEYS_V11,
    "teaching_interaction_mode",
    *_TEACHING_WEIGHT_KEYS,
}
_COGNITION_KEYS_V13: Final[set[str]] = {
    *_COGNITION_KEYS_V12,
    "production_catalog",
    "production_knowledge_mode",
}
_COGNITION_KEYS_V15: Final[set[str]] = {
    *_COGNITION_KEYS_V13,
    "territorial_claim_mode",
}
_COGNITION_KEYS_V16: Final[set[str]] = {
    *_COGNITION_KEYS_V15,
    "group_formation_mode",
}
_COGNITION_KEYS_V17: Final[set[str]] = {
    *_COGNITION_KEYS_V16,
    "social_norm_mode",
}
_COGNITION_KEYS_V18: Final[set[str]] = {
    *_COGNITION_KEYS_V17,
    "social_convention_mode",
}
_COGNITION_KEYS_V19: Final[set[str]] = {
    *_COGNITION_KEYS_V18,
    "artifact_interpretation_mode",
}
_COGNITION_KEYS_V20: Final[set[str]] = {
    *_COGNITION_KEYS_V19,
    "semantic_naming_mode",
}
_COGNITION_KEYS_V21: Final[set[str]] = {
    *_COGNITION_KEYS_V20,
    "cultural_narrative_mode",
}
_BUDGET_LIMIT_KEYS: Final[tuple[str, ...]] = (
    "max_llm_calls_per_tick",
    "max_tokens_per_tick",
    "max_imagination_branches",
    "max_planning_depth",
    "max_recalled_memories",
    "max_tom_targets",
    "reflection_interval_ticks",
    "timeout_seconds",
)
_COGNITION_KEYS_V22: Final[set[str]] = {
    *_COGNITION_KEYS_V21,
    "cognitive_budget_mode",
    *_BUDGET_LIMIT_KEYS,
}
_COGNITION_KEYS_V46: Final[set[str]] = {
    *_COGNITION_KEYS_V22,
    "symbolic_language_mode",
}
_COGNITION_KEYS_V47: Final[set[str]] = {
    *_COGNITION_KEYS_V46,
    "translation_mode",
}
_COGNITION_KEYS_V49: Final[set[str]] = {
    *_COGNITION_KEYS_V47,
    "institution_concept_mode",
}
_COGNITION_KEYS_V50: Final[set[str]] = {
    *_COGNITION_KEYS_V49,
    "office_succession_mode",
}
_COGNITION_KEYS_V51: Final[set[str]] = {
    *_COGNITION_KEYS_V50,
    "collective_decision_mode",
}
_COGNITION_KEYS_V52: Final[set[str]] = {
    *_COGNITION_KEYS_V51,
    "mediation_mode",
}
_COGNITION_KEYS_V53: Final[set[str]] = {
    *_COGNITION_KEYS_V52,
    "institutional_memory_mode",
}
_COGNITION_KEYS_V54: Final[set[str]] = {
    *_COGNITION_KEYS_V53,
    "institutional_decay_mode",
}
_SKILL_SCHEMA_VERSIONS: Final[frozenset[str]] = frozenset(
    {
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }
)
_COGNITION_SCHEMA_CONSOLIDATION: Final[frozenset[str]] = frozenset(
    {
        RUNNER_SCHEMA_VERSION_V5,
        RUNNER_SCHEMA_VERSION_V6,
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }
)
_COGNITION_SCHEMA_REFLECTION: Final[frozenset[str]] = frozenset(
    {
        RUNNER_SCHEMA_VERSION_V6,
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }
)
_COGNITION_SCHEMA_PROSPECTIVE: Final[frozenset[str]] = frozenset(
    {
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }
)
_COGNITION_SCHEMA_COUNTERFACTUAL: Final[frozenset[str]] = frozenset(
    {
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }
)
_COGNITION_SCHEMA_STRATEGY: Final[frozenset[str]] = frozenset(
    {
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }
)
_COGNITION_SCHEMA_REPUTATION: Final[frozenset[str]] = frozenset(
    {
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }
)


def _encode_production_catalog(catalog: object) -> list[dict[str, Any]]:
    from world.production import ProductionCatalog

    if type(catalog) is not ProductionCatalog:
        raise RunnerSerializationError("invalid_model", "production_catalog")
    return [_encode_production_recipe(recipe) for recipe in catalog.recipes]


def _encode_production_recipe(recipe: object) -> dict[str, Any]:
    from world.production import ProductionRecipe

    if type(recipe) is not ProductionRecipe:
        raise RunnerSerializationError("invalid_model", "production_catalog")
    return {
        "action": recipe.action.value,
        "duration_ticks": recipe.duration_ticks,
        "inputs": [_encode_production_input(item) for item in recipe.inputs],
        "output": _encode_production_output(recipe.output),
        "recipe_id": recipe.recipe_id.value,
        "success_probability": recipe.success_probability,
        "tool_role": None if recipe.tool_role is None else recipe.tool_role.value,
    }


def _encode_production_input(item: object) -> dict[str, Any]:
    from world.production import HeldItemKindInput, HeldItemNameInput, ResourceNameInput

    if type(item) is ResourceNameInput:
        return {"kind": "resource_name", "name": item.name}
    if type(item) is HeldItemNameInput:
        return {"kind": "held_name", "name": item.name}
    if type(item) is HeldItemKindInput:
        return {"item_kind": item.item_kind.value, "kind": "held_kind"}
    raise RunnerSerializationError("invalid_model", "production_catalog")


def _encode_production_output(item: object) -> dict[str, Any]:
    from world.production import (
        ItemProduct,
        RepairProduct,
        ShelterProduct,
        StoreProduct,
    )

    if type(item) is ItemProduct:
        return {
            "item_kind": item.item_kind.value,
            "kind": "item",
            "load": item.load.value,
            "name": item.name,
            "tool_role": None if item.tool_role is None else item.tool_role.value,
        }
    if type(item) is ShelterProduct:
        return {
            "initial_integrity": item.initial_integrity,
            "kind": "shelter",
            "structure_kind": item.structure_kind.value,
        }
    if type(item) is RepairProduct:
        return {"integrity_delta": item.integrity_delta, "kind": "repair"}
    if type(item) is StoreProduct:
        return {
            "initial_integrity": item.initial_integrity,
            "initial_stored_quantity": item.initial_stored_quantity,
            "kind": "store",
            "quantity_delta": item.quantity_delta,
        }
    raise RunnerSerializationError("invalid_model", "production_catalog")


def _decode_production_catalog(data: list[object], *, path: str) -> ProductionCatalog:
    from world.production import ProductionCatalog

    recipes: list[ProductionRecipe] = []
    for index, item in enumerate(data):
        if not isinstance(item, dict):
            raise RunnerSerializationError("invalid_object", f"{path}[{index}]")
        recipes.append(_decode_production_recipe(item, path=f"{path}[{index}]"))
    try:
        return ProductionCatalog(tuple(recipes))
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _decode_production_recipe(
    data: Mapping[str, Any], *, path: str
) -> ProductionRecipe:
    from world.identifiers import RecipeId
    from world.production import ProductionAction, ProductionRecipe, ToolRole

    _require_keys(
        data,
        {
            "action",
            "duration_ticks",
            "inputs",
            "output",
            "recipe_id",
            "success_probability",
            "tool_role",
        },
        path=path,
    )
    inputs_raw = data["inputs"]
    output_raw = data["output"]
    if not isinstance(inputs_raw, list) or not inputs_raw:
        raise RunnerSerializationError("invalid_array", f"{path}.inputs")
    if not isinstance(output_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.output")
    tool_role_raw = data["tool_role"]
    tool_role = None
    if tool_role_raw is not None:
        if type(tool_role_raw) is not str:
            raise RunnerSerializationError("invalid_enum", f"{path}.tool_role")
        try:
            tool_role = ToolRole(tool_role_raw)
        except ValueError as exc:
            raise RunnerSerializationError("invalid_enum", f"{path}.tool_role") from exc
    try:
        return ProductionRecipe(
            recipe_id=RecipeId(_str_field(data, "recipe_id", path=path)),
            action=ProductionAction(_str_field(data, "action", path=path)),
            duration_ticks=_nonneg_int_field(data, "duration_ticks", path=path),
            success_probability=_required_float(data, "success_probability", path=path),
            inputs=tuple(
                _decode_production_input(item, path=f"{path}.inputs[{index}]")
                for index, item in enumerate(inputs_raw)
            ),
            output=_decode_production_output(output_raw, path=f"{path}.output"),
            tool_role=tool_role,
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _decode_production_input(data: object, *, path: str) -> ProductionInput:
    from world.production import HeldItemKindInput, HeldItemNameInput, ResourceNameInput
    from world.values import ItemKind

    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    kind = _str_field(data, "kind", path=path)
    if kind == "resource_name":
        _require_keys(data, {"kind", "name"}, path=path)
        return ResourceNameInput(name=_str_field(data, "name", path=path))
    if kind == "held_name":
        _require_keys(data, {"kind", "name"}, path=path)
        return HeldItemNameInput(name=_str_field(data, "name", path=path))
    if kind == "held_kind":
        _require_keys(data, {"item_kind", "kind"}, path=path)
        try:
            return HeldItemKindInput(
                item_kind=ItemKind(_str_field(data, "item_kind", path=path))
            )
        except ValueError as exc:
            raise RunnerSerializationError("invalid_enum", f"{path}.item_kind") from exc
    raise RunnerSerializationError("invalid_enum", f"{path}.kind")


def _decode_production_output(
    data: Mapping[str, Any], *, path: str
) -> ProductionOutput:
    from world.production import (
        ItemProduct,
        RepairProduct,
        ShelterProduct,
        StoreProduct,
        StructureKind,
        ToolRole,
    )
    from world.values import ItemKind, ItemLoad

    kind = _str_field(data, "kind", path=path)
    if kind == "item":
        _require_keys(
            data,
            {"item_kind", "kind", "load", "name", "tool_role"},
            path=path,
        )
        tool_role_raw = data["tool_role"]
        tool_role = None
        if tool_role_raw is not None:
            try:
                tool_role = ToolRole(tool_role_raw)
            except ValueError as exc:
                raise RunnerSerializationError(
                    "invalid_enum", f"{path}.tool_role"
                ) from exc
        try:
            return ItemProduct(
                item_kind=ItemKind(_str_field(data, "item_kind", path=path)),
                name=_str_field(data, "name", path=path),
                load=ItemLoad(_nonneg_int_field(data, "load", path=path)),
                tool_role=tool_role,
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", path) from exc
    if kind == "shelter":
        _require_keys(data, {"initial_integrity", "kind", "structure_kind"}, path=path)
        try:
            return ShelterProduct(
                structure_kind=StructureKind(
                    _str_field(data, "structure_kind", path=path)
                ),
                initial_integrity=_required_float(data, "initial_integrity", path=path),
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", path) from exc
    if kind == "repair":
        _require_keys(data, {"integrity_delta", "kind"}, path=path)
        try:
            return RepairProduct(
                integrity_delta=_required_float(data, "integrity_delta", path=path)
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", path) from exc
    if kind == "store":
        _require_keys(
            data,
            {
                "initial_integrity",
                "initial_stored_quantity",
                "kind",
                "quantity_delta",
            },
            path=path,
        )
        try:
            return StoreProduct(
                quantity_delta=_nonneg_int_field(data, "quantity_delta", path=path),
                initial_integrity=_required_float(data, "initial_integrity", path=path),
                initial_stored_quantity=_nonneg_int_field(
                    data, "initial_stored_quantity", path=path
                ),
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", path) from exc
    raise RunnerSerializationError("invalid_enum", f"{path}.kind")


def _encode_cognition(
    value: AgentCognitionSpec, *, schema_version: str
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "agent_id": value.agent_id.value,
        "drive_overrides": [
            _encode_drive_override(item) for item in value.drive_overrides
        ],
        "imagination_mode": value.imagination_mode.value,
        "memory_mode": value.memory_mode.value,
        "policy_version": value.policy_version,
    }
    if schema_version in _COGNITION_SCHEMA_CONSOLIDATION:
        payload["consolidation_mode"] = value.consolidation_mode.value
    if schema_version in _COGNITION_SCHEMA_REFLECTION:
        payload["reflection_mode"] = value.reflection_mode.value
    if schema_version in _COGNITION_SCHEMA_PROSPECTIVE:
        payload["prospective_mode"] = value.prospective_mode.value
    if schema_version in _COGNITION_SCHEMA_COUNTERFACTUAL:
        payload["counterfactual_mode"] = value.counterfactual_mode.value
    if schema_version in _COGNITION_SCHEMA_STRATEGY:
        payload["communication_strategy_mode"] = value.communication_strategy_mode.value
    if schema_version in _COGNITION_SCHEMA_REPUTATION:
        payload["reputation_mode"] = value.reputation_mode.value
    if schema_version in _SKILL_SCHEMA_VERSIONS:
        payload["skill_learning_mode"] = value.skill_learning_mode.value
        for name in _SKILL_RATE_KEYS:
            payload[name] = getattr(value, name)
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["teaching_interaction_mode"] = value.teaching_interaction_mode.value
        for name in _TEACHING_WEIGHT_KEYS:
            payload[name] = getattr(value, name)
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["production_knowledge_mode"] = value.production_knowledge_mode.value
        payload["production_catalog"] = _encode_production_catalog(
            value.production_catalog
        )
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["territorial_claim_mode"] = value.territorial_claim_mode.value
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["group_formation_mode"] = value.group_formation_mode.value
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["social_norm_mode"] = value.social_norm_mode.value
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["social_convention_mode"] = value.social_convention_mode.value
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["artifact_interpretation_mode"] = (
            value.artifact_interpretation_mode.value
        )
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["semantic_naming_mode"] = value.semantic_naming_mode.value
        if schema_version in {
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            payload["symbolic_language_mode"] = value.symbolic_language_mode.value
        if schema_version in {
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            payload["translation_mode"] = value.translation_mode.value
        if schema_version in {
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            payload["institution_concept_mode"] = value.institution_concept_mode.value
        if schema_version in {
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            payload["office_succession_mode"] = value.office_succession_mode.value
        if schema_version in {
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            payload["collective_decision_mode"] = value.collective_decision_mode.value
        if schema_version in {
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            payload["mediation_mode"] = value.mediation_mode.value
        if schema_version in {
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            payload["institutional_memory_mode"] = value.institutional_memory_mode.value
        if schema_version in {
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            payload["institutional_decay_mode"] = value.institutional_decay_mode.value
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["cultural_narrative_mode"] = value.cultural_narrative_mode.value
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        payload["cognitive_budget_mode"] = value.cognitive_budget_mode.value
        limits = value.cognitive_budget_limits
        if value.cognitive_budget_mode is CognitiveBudgetMode.ENFORCED:
            if limits is None:
                raise RunnerSerializationError(
                    "invalid_model", "$.cognitive_budget_limits"
                )
            payload["max_llm_calls_per_tick"] = limits.max_llm_calls_per_tick
            payload["max_tokens_per_tick"] = limits.max_tokens_per_tick
            payload["max_imagination_branches"] = limits.max_imagination_branches
            payload["max_planning_depth"] = limits.max_planning_depth
            payload["max_recalled_memories"] = limits.max_recalled_memories
            payload["max_tom_targets"] = limits.max_tom_targets
            payload["reflection_interval_ticks"] = limits.reflection_interval_ticks
            payload["timeout_seconds"] = limits.timeout_seconds
        elif schema_version in {
            RUNNER_SCHEMA_VERSION_V23,
            RUNNER_SCHEMA_VERSION_V24,
            RUNNER_SCHEMA_VERSION_V25,
            RUNNER_SCHEMA_VERSION_V26,
            RUNNER_SCHEMA_VERSION_V27,
            RUNNER_SCHEMA_VERSION_V28,
            RUNNER_SCHEMA_VERSION_V29,
            RUNNER_SCHEMA_VERSION_V30,
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            # Full v22 keyset on v23+; DISABLED budgets encode null limit keys.
            for key in _BUDGET_LIMIT_KEYS:
                payload[key] = None
        else:
            if limits is None:
                raise RunnerSerializationError(
                    "invalid_model", "$.cognitive_budget_limits"
                )
            payload["max_llm_calls_per_tick"] = limits.max_llm_calls_per_tick
            payload["max_tokens_per_tick"] = limits.max_tokens_per_tick
            payload["max_imagination_branches"] = limits.max_imagination_branches
            payload["max_planning_depth"] = limits.max_planning_depth
            payload["max_recalled_memories"] = limits.max_recalled_memories
            payload["max_tom_targets"] = limits.max_tom_targets
            payload["reflection_interval_ticks"] = limits.reflection_interval_ticks
            payload["timeout_seconds"] = limits.timeout_seconds
    return payload


def _decode_cognition(
    data: dict[str, Any], *, path: str, schema_version: str
) -> AgentCognitionSpec:
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        if schema_version in {
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            _require_keys(data, _COGNITION_KEYS_V54, path=path)
        elif schema_version == RUNNER_SCHEMA_VERSION_V53:
            _require_keys(data, _COGNITION_KEYS_V53, path=path)
        elif schema_version == RUNNER_SCHEMA_VERSION_V52:
            _require_keys(data, _COGNITION_KEYS_V52, path=path)
        elif schema_version == RUNNER_SCHEMA_VERSION_V51:
            _require_keys(data, _COGNITION_KEYS_V51, path=path)
        elif schema_version == RUNNER_SCHEMA_VERSION_V50:
            _require_keys(data, _COGNITION_KEYS_V50, path=path)
        elif schema_version == RUNNER_SCHEMA_VERSION_V49:
            _require_keys(data, _COGNITION_KEYS_V49, path=path)
        elif schema_version in {
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
        }:
            _require_keys(data, _COGNITION_KEYS_V47, path=path)
        elif schema_version == RUNNER_SCHEMA_VERSION_V46:
            _require_keys(data, _COGNITION_KEYS_V46, path=path)
        else:
            _require_keys(data, _COGNITION_KEYS_V22, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V21:
        _require_keys(data, _COGNITION_KEYS_V21, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V20:
        _require_keys(data, _COGNITION_KEYS_V20, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V19:
        _require_keys(data, _COGNITION_KEYS_V19, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V18:
        _require_keys(data, _COGNITION_KEYS_V18, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V17:
        _require_keys(data, _COGNITION_KEYS_V17, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V16:
        _require_keys(data, _COGNITION_KEYS_V16, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V15:
        _require_keys(data, _COGNITION_KEYS_V15, path=path)
    elif schema_version in {RUNNER_SCHEMA_VERSION_V13, RUNNER_SCHEMA_VERSION_V14}:
        _require_keys(data, _COGNITION_KEYS_V13, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V12:
        _require_keys(data, _COGNITION_KEYS_V12, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V11:
        _require_keys(data, _COGNITION_KEYS_V11, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V10:
        _require_keys(data, _COGNITION_KEYS_V10, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V9:
        _require_keys(data, _COGNITION_KEYS_V9, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V8:
        _require_keys(data, _COGNITION_KEYS_V8, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V7:
        _require_keys(data, _COGNITION_KEYS_V7, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V6:
        _require_keys(data, _COGNITION_KEYS_V6, path=path)
    elif schema_version == RUNNER_SCHEMA_VERSION_V5:
        _require_keys(data, _COGNITION_KEYS_V5, path=path)
    else:
        _require_keys(data, _COGNITION_KEYS_V4, path=path)
    consolidation_mode = ConsolidationMode.DISABLED
    reflection_mode = ReflectionMode.DISABLED
    prospective_mode = ProspectiveImaginationMode.DISABLED
    counterfactual_mode = CounterfactualMode.DISABLED
    communication_strategy_mode = CommunicationStrategyMode.DISABLED
    reputation_mode = ReputationMode.DISABLED
    skill_learning_mode = SkillLearningMode.DISABLED
    teaching_interaction_mode = TeachingInteractionMode.DISABLED
    territorial_claim_mode = TerritorialClaimMode.DISABLED
    group_formation_mode = GroupFormationMode.DISABLED
    social_norm_mode = SocialNormMode.DISABLED
    social_convention_mode = SocialConventionMode.DISABLED
    artifact_interpretation_mode = ArtifactInterpretationMode.DISABLED
    semantic_naming_mode = SemanticNamingMode.DISABLED
    symbolic_language_mode = SymbolicLanguageMode.DISABLED
    skill_rates: dict[str, float] = {}
    teaching_weights: dict[str, float | int] = {}
    if schema_version in _COGNITION_SCHEMA_CONSOLIDATION:
        try:
            consolidation_mode = ConsolidationMode(
                _str_field(data, "consolidation_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.consolidation_mode"
            ) from exc
    if schema_version in _COGNITION_SCHEMA_REFLECTION:
        try:
            reflection_mode = ReflectionMode(
                _str_field(data, "reflection_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.reflection_mode"
            ) from exc
    if schema_version in _COGNITION_SCHEMA_PROSPECTIVE:
        try:
            prospective_mode = ProspectiveImaginationMode(
                _str_field(data, "prospective_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.prospective_mode"
            ) from exc
    if schema_version in _COGNITION_SCHEMA_COUNTERFACTUAL:
        try:
            counterfactual_mode = CounterfactualMode(
                _str_field(data, "counterfactual_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.counterfactual_mode"
            ) from exc
    if schema_version in _COGNITION_SCHEMA_STRATEGY:
        try:
            communication_strategy_mode = CommunicationStrategyMode(
                _str_field(data, "communication_strategy_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.communication_strategy_mode"
            ) from exc
    if schema_version in _COGNITION_SCHEMA_REPUTATION:
        try:
            reputation_mode = ReputationMode(
                _str_field(data, "reputation_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.reputation_mode"
            ) from exc
    if schema_version in _SKILL_SCHEMA_VERSIONS:
        try:
            skill_learning_mode = SkillLearningMode(
                _str_field(data, "skill_learning_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.skill_learning_mode"
            ) from exc
        for name in _SKILL_RATE_KEYS:
            skill_rates[name] = _required_float(data, name, path=path)
    production_knowledge_mode = ProductionKnowledgeMode.DISABLED
    production_catalog = None
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            teaching_interaction_mode = TeachingInteractionMode(
                _str_field(data, "teaching_interaction_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.teaching_interaction_mode"
            ) from exc
        for name in _TEACHING_WEIGHT_KEYS:
            if name == "offer_window":
                teaching_weights[name] = _nonneg_int_field(data, name, path=path)
            else:
                teaching_weights[name] = _required_float(data, name, path=path)
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            production_knowledge_mode = ProductionKnowledgeMode(
                _str_field(data, "production_knowledge_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.production_knowledge_mode"
            ) from exc
        catalog_raw = data.get("production_catalog")
        if not isinstance(catalog_raw, list):
            raise RunnerSerializationError(
                "invalid_array", f"{path}.production_catalog"
            )
        production_catalog = _decode_production_catalog(
            catalog_raw, path=f"{path}.production_catalog"
        )
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            territorial_claim_mode = TerritorialClaimMode(
                _str_field(data, "territorial_claim_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.territorial_claim_mode"
            ) from exc
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            group_formation_mode = GroupFormationMode(
                _str_field(data, "group_formation_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.group_formation_mode"
            ) from exc
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            social_norm_mode = SocialNormMode(
                _str_field(data, "social_norm_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.social_norm_mode"
            ) from exc
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            social_convention_mode = SocialConventionMode(
                _str_field(data, "social_convention_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.social_convention_mode"
            ) from exc
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            artifact_interpretation_mode = ArtifactInterpretationMode(
                _str_field(data, "artifact_interpretation_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.artifact_interpretation_mode"
            ) from exc
    cultural_narrative_mode = CulturalNarrativeMode.DISABLED
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            semantic_naming_mode = SemanticNamingMode(
                _str_field(data, "semantic_naming_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.semantic_naming_mode"
            ) from exc
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            symbolic_language_mode = SymbolicLanguageMode(
                _str_field(data, "symbolic_language_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.symbolic_language_mode"
            ) from exc
    translation_mode = TranslationMode.DISABLED
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            translation_mode = TranslationMode(
                _str_field(data, "translation_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.translation_mode"
            ) from exc
    institution_concept_mode = InstitutionConceptMode.DISABLED
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            institution_concept_mode = InstitutionConceptMode(
                _str_field(data, "institution_concept_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.institution_concept_mode"
            ) from exc
    office_succession_mode = OfficeSuccessionMode.DISABLED
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            office_succession_mode = OfficeSuccessionMode(
                _str_field(data, "office_succession_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.office_succession_mode"
            ) from exc
    collective_decision_mode = CollectiveDecisionMode.DISABLED
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            collective_decision_mode = CollectiveDecisionMode(
                _str_field(data, "collective_decision_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.collective_decision_mode"
            ) from exc
    mediation_mode = MediationMode.DISABLED
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            mediation_mode = MediationMode(
                _str_field(data, "mediation_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.mediation_mode"
            ) from exc
    institutional_memory_mode = InstitutionalMemoryMode.DISABLED
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            institutional_memory_mode = InstitutionalMemoryMode(
                _str_field(data, "institutional_memory_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.institutional_memory_mode"
            ) from exc
    institutional_decay_mode = InstitutionalDecayMode.DISABLED
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            institutional_decay_mode = InstitutionalDecayMode(
                _str_field(data, "institutional_decay_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.institutional_decay_mode"
            ) from exc
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            cultural_narrative_mode = CulturalNarrativeMode(
                _str_field(data, "cultural_narrative_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.cultural_narrative_mode"
            ) from exc
    cognitive_budget_mode = CognitiveBudgetMode.DISABLED
    cognitive_budget_limits: CognitiveBudgetLimits | None = None
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            cognitive_budget_mode = CognitiveBudgetMode(
                _str_field(data, "cognitive_budget_mode", path=path)
            )
        except RunnerSerializationError:
            raise
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_enum", f"{path}.cognitive_budget_mode"
            ) from exc
        if (
            schema_version
            in {
                RUNNER_SCHEMA_VERSION_V23,
                RUNNER_SCHEMA_VERSION_V24,
                RUNNER_SCHEMA_VERSION_V25,
                RUNNER_SCHEMA_VERSION_V26,
                RUNNER_SCHEMA_VERSION_V27,
                RUNNER_SCHEMA_VERSION_V28,
                RUNNER_SCHEMA_VERSION_V29,
                RUNNER_SCHEMA_VERSION_V30,
                RUNNER_SCHEMA_VERSION_V31,
                RUNNER_SCHEMA_VERSION_V32,
                RUNNER_SCHEMA_VERSION_V33,
                RUNNER_SCHEMA_VERSION_V34,
                RUNNER_SCHEMA_VERSION_V35,
                RUNNER_SCHEMA_VERSION_V36,
                RUNNER_SCHEMA_VERSION_V37,
                RUNNER_SCHEMA_VERSION_V38,
                RUNNER_SCHEMA_VERSION_V39,
                RUNNER_SCHEMA_VERSION_V40,
                RUNNER_SCHEMA_VERSION_V41,
                RUNNER_SCHEMA_VERSION_V42,
                RUNNER_SCHEMA_VERSION_V43,
                RUNNER_SCHEMA_VERSION_V44,
                RUNNER_SCHEMA_VERSION_V45,
                RUNNER_SCHEMA_VERSION_V46,
                RUNNER_SCHEMA_VERSION_V47,
                RUNNER_SCHEMA_VERSION_V48,
                RUNNER_SCHEMA_VERSION_V49,
                RUNNER_SCHEMA_VERSION_V50,
                RUNNER_SCHEMA_VERSION_V51,
                RUNNER_SCHEMA_VERSION_V52,
                RUNNER_SCHEMA_VERSION_V53,
                RUNNER_SCHEMA_VERSION_V54,
                RUNNER_SCHEMA_VERSION_V55,
                RUNNER_SCHEMA_VERSION_V56,
                RUNNER_SCHEMA_VERSION_V57,
                RUNNER_SCHEMA_VERSION_V58,
                RUNNER_SCHEMA_VERSION_V59,
                RUNNER_SCHEMA_VERSION_V60,
                RUNNER_SCHEMA_VERSION_V61,
                RUNNER_SCHEMA_VERSION_V62,
                RUNNER_SCHEMA_VERSION_V63,
            }
            and cognitive_budget_mode is CognitiveBudgetMode.DISABLED
        ):
            for key in _BUDGET_LIMIT_KEYS:
                if data.get(key) is not None:
                    raise RunnerSerializationError("invalid_model", f"{path}.{key}")
            cognitive_budget_limits = None
        else:
            try:
                cognitive_budget_limits = CognitiveBudgetLimits(
                    max_llm_calls_per_tick=_nonneg_int_field(
                        data, "max_llm_calls_per_tick", path=path
                    ),
                    max_tokens_per_tick=_nonneg_int_field(
                        data, "max_tokens_per_tick", path=path
                    ),
                    max_imagination_branches=_nonneg_int_field(
                        data, "max_imagination_branches", path=path
                    ),
                    max_planning_depth=_nonneg_int_field(
                        data, "max_planning_depth", path=path
                    ),
                    max_recalled_memories=_nonneg_int_field(
                        data, "max_recalled_memories", path=path
                    ),
                    max_tom_targets=_nonneg_int_field(
                        data, "max_tom_targets", path=path
                    ),
                    reflection_interval_ticks=_nonneg_int_field(
                        data, "reflection_interval_ticks", path=path
                    ),
                    timeout_seconds=_required_float(data, "timeout_seconds", path=path),
                )
            except RunnerSerializationError:
                raise
            except (TypeError, ValueError) as exc:
                raise RunnerSerializationError(
                    "invalid_model", f"{path}.cognitive_budget_limits"
                ) from exc
    overrides_raw = data["drive_overrides"]
    if not isinstance(overrides_raw, list):
        raise RunnerSerializationError("invalid_array", f"{path}.drive_overrides")
    overrides: list[DriveOverrideSpec] = []
    for index, item in enumerate(overrides_raw):
        if not isinstance(item, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.drive_overrides[{index}]"
            )
        overrides.append(
            _decode_drive_override(item, path=f"{path}.drive_overrides[{index}]")
        )
    try:
        return AgentCognitionSpec(
            agent_id=AgentId(_str_field(data, "agent_id", path=path)),
            memory_mode=MemoryMode(_str_field(data, "memory_mode", path=path)),
            imagination_mode=ImaginationMode(
                _str_field(data, "imagination_mode", path=path)
            ),
            drive_overrides=tuple(overrides),
            policy_version=_str_field(data, "policy_version", path=path),
            consolidation_mode=consolidation_mode,
            reflection_mode=reflection_mode,
            prospective_mode=prospective_mode,
            counterfactual_mode=counterfactual_mode,
            communication_strategy_mode=communication_strategy_mode,
            reputation_mode=reputation_mode,
            skill_learning_mode=skill_learning_mode,
            teaching_interaction_mode=teaching_interaction_mode,
            practice_rate=skill_rates.get("practice_rate", 0.02),
            success_rate=skill_rates.get("success_rate", 0.05),
            failure_rate=skill_rates.get("failure_rate", 0.01),
            instruction_rate=skill_rates.get("instruction_rate", 0.04),
            observation_rate=skill_rates.get("observation_rate", 0.01),
            probability_gain=skill_rates.get("probability_gain", 0.50),
            efficiency_gain=skill_rates.get("efficiency_gain", 0.50),
            belief_practice_rate=skill_rates.get("belief_practice_rate", 0.00),
            belief_success_rate=skill_rates.get("belief_success_rate", 0.10),
            belief_failure_rate=skill_rates.get("belief_failure_rate", 0.00),
            belief_instruction_rate=skill_rates.get("belief_instruction_rate", 0.08),
            belief_observation_rate=skill_rates.get("belief_observation_rate", 0.02),
            belief_prior=skill_rates.get("belief_prior", 1.0),
            belief_action_weight=skill_rates.get("belief_action_weight", 0.25),
            demonstration_rate=float(teaching_weights.get("demonstration_rate", 0.02)),
            practice_together_rate=float(
                teaching_weights.get("practice_together_rate", 0.02)
            ),
            offer_window=int(teaching_weights.get("offer_window", 8)),
            belief_explain_rate=float(
                teaching_weights.get("belief_explain_rate", 0.08)
            ),
            explain_low_below=float(teaching_weights.get("explain_low_below", 0.34)),
            explain_high_at=float(teaching_weights.get("explain_high_at", 0.67)),
            teaching_response_weight=float(
                teaching_weights.get("teaching_response_weight", 0.25)
            ),
            production_knowledge_mode=production_knowledge_mode,
            territorial_claim_mode=territorial_claim_mode,
            group_formation_mode=group_formation_mode,
            social_norm_mode=social_norm_mode,
            social_convention_mode=social_convention_mode,
            artifact_interpretation_mode=artifact_interpretation_mode,
            semantic_naming_mode=semantic_naming_mode,
            symbolic_language_mode=symbolic_language_mode,
            translation_mode=translation_mode,
            institution_concept_mode=institution_concept_mode,
            office_succession_mode=office_succession_mode,
            collective_decision_mode=collective_decision_mode,
            mediation_mode=mediation_mode,
            institutional_memory_mode=institutional_memory_mode,
            institutional_decay_mode=institutional_decay_mode,
            cultural_narrative_mode=cultural_narrative_mode,
            cognitive_budget_mode=cognitive_budget_mode,
            cognitive_budget_limits=cognitive_budget_limits,
            **(
                {}
                if production_catalog is None
                else {"production_catalog": production_catalog}
            ),
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_agent(value: AgentRunnerSpec, *, schema_version: str) -> dict[str, Any]:
    if schema_version in {RUNNER_SCHEMA_VERSION_V44, RUNNER_SCHEMA_VERSION_V45}:
        schema_version = RUNNER_SCHEMA_VERSION_V43
    payload: dict[str, Any] = {
        "agent_id": value.agent_id.value,
        "cognition": _encode_cognition(value.cognition, schema_version=schema_version),
        "entity_id": value.entity_id.value,
    }
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V2,
        RUNNER_SCHEMA_VERSION_V3,
        RUNNER_SCHEMA_VERSION_V4,
        RUNNER_SCHEMA_VERSION_V5,
        RUNNER_SCHEMA_VERSION_V6,
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        assert value.name is not None
        payload["name"] = value.name
        payload["initial_goals"] = [_encode_goal(goal) for goal in value.initial_goals]
    return payload


def _decode_agent(
    data: dict[str, Any], *, path: str, schema_version: str
) -> AgentRunnerSpec:
    if schema_version in {RUNNER_SCHEMA_VERSION_V44, RUNNER_SCHEMA_VERSION_V45}:
        schema_version = RUNNER_SCHEMA_VERSION_V43
    if schema_version == RUNNER_SCHEMA_VERSION_V1:
        _require_keys(data, {"agent_id", "entity_id", "cognition"}, path=path)
        cognition_raw = data["cognition"]
        if not isinstance(cognition_raw, dict):
            raise RunnerSerializationError("invalid_object", f"{path}.cognition")
        try:
            agent_id = AgentId(_str_field(data, "agent_id", path=path))
            # Explicit V1 upgrade: name defaults to agent_id; goals empty.
            return AgentRunnerSpec(
                agent_id=agent_id,
                entity_id=EntityId(_str_field(data, "entity_id", path=path)),
                cognition=_decode_cognition(
                    cognition_raw,
                    path=f"{path}.cognition",
                    schema_version=schema_version,
                ),
                name=agent_id.value,
                initial_goals=(),
            )
        except RunnerSerializationError:
            raise
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", path) from exc

    _require_keys(
        data,
        {"agent_id", "entity_id", "cognition", "name", "initial_goals"},
        path=path,
    )
    cognition_raw = data["cognition"]
    if not isinstance(cognition_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.cognition")
    goals_raw = data["initial_goals"]
    if not isinstance(goals_raw, list):
        raise RunnerSerializationError("invalid_array", f"{path}.initial_goals")
    goals: list[Goal] = []
    for index, item in enumerate(goals_raw):
        if not isinstance(item, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.initial_goals[{index}]"
            )
        try:
            goals.append(_decode_goal(item, path=f"{path}.initial_goals[{index}]"))
        except DomainSerializationError as exc:
            raise _map_domain(exc) from exc
    try:
        return AgentRunnerSpec(
            agent_id=AgentId(_str_field(data, "agent_id", path=path)),
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            cognition=_decode_cognition(
                cognition_raw,
                path=f"{path}.cognition",
                schema_version=schema_version,
            ),
            name=_str_field(data, "name", path=path),
            initial_goals=tuple(goals),
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_scenario(value: WorldScenarioSpec) -> dict[str, Any]:
    try:
        return {
            "bodies": [_encode_agent_body(body) for body in value.bodies],
            "items": [_encode_item(item) for item in value.items],
            "locations": [_encode_location(loc) for loc in value.locations],
            "physical_rules": _encode_physical_rules(value.physical_rules),
            "resources": [_encode_resource(item) for item in value.resources],
            "revision": value.revision.value,
            "rules_fingerprint": physical_rules_fingerprint(value.physical_rules),
            "weather": [_encode_weather(item) for item in value.weather],
            "world_id": value.world_id.value,
        }
    except DomainSerializationError as exc:
        raise _map_domain(exc) from exc


def _decode_scenario(data: dict[str, Any], *, path: str) -> WorldScenarioSpec:
    _require_keys(
        data,
        {
            "world_id",
            "revision",
            "physical_rules",
            "rules_fingerprint",
            "locations",
            "bodies",
            "items",
            "resources",
            "weather",
        },
        path=path,
    )
    rules_raw = data["physical_rules"]
    if not isinstance(rules_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.physical_rules")
    try:
        rules = _decode_physical_rules(rules_raw, path=f"{path}.physical_rules")
    except DomainSerializationError as exc:
        raise _map_domain(exc) from exc
    expected = _str_field(data, "rules_fingerprint", path=path)
    actual = physical_rules_fingerprint(rules)
    care_fields = {"feed_hunger_relief", "feed_thirst_relief", "transport_fatigue"}
    if not care_fields.intersection(rules_raw):
        # The decoder accepts the exact pre-care shape. Its recorded hash covers
        # that original shape, rather than defaults introduced during decoding.
        actual = hashlib.sha256(
            json.dumps(rules_raw, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
    if actual != expected:
        raise RunnerSerializationError("hash_mismatch", f"{path}.rules_fingerprint")

    def _decode_list(key: str, decoder: Any) -> tuple[Any, ...]:
        raw = data[key]
        if not isinstance(raw, list):
            raise RunnerSerializationError("invalid_array", f"{path}.{key}")
        items: list[Any] = []
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                raise RunnerSerializationError(
                    "invalid_object", f"{path}.{key}[{index}]"
                )
            try:
                items.append(decoder(item, path=f"{path}.{key}[{index}]"))
            except DomainSerializationError as exc:
                raise _map_domain(exc) from exc
        return tuple(items)

    try:
        return WorldScenarioSpec(
            world_id=WorldId(_str_field(data, "world_id", path=path)),
            revision=WorldRevision(_nonneg_int_field(data, "revision", path=path)),
            physical_rules=rules,
            locations=_decode_list("locations", _decode_location),
            bodies=_decode_list("bodies", _decode_agent_body),
            items=_decode_list("items", _decode_item),
            resources=_decode_list("resources", _decode_resource),
            weather=_decode_list("weather", _decode_weather),
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _require_positive_number_field(
    data: Mapping[str, Any], key: str, *, path: str
) -> float:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RunnerSerializationError("invalid_number", f"{path}.{key}")
    number = float(value)
    if number != number or number in {float("inf"), float("-inf")} or number <= 0.0:
        raise RunnerSerializationError("invalid_number", f"{path}.{key}")
    return number


def _decode_recording_policy(raw: str, *, path: str) -> RecordingPolicy:
    """Decode recording policy; map legacy ``recorded`` → ``replay`` once."""
    global _RECORDED_ALIAS_WARNED
    value = raw
    if value == "recorded":
        if not _RECORDED_ALIAS_WARNED:
            _LOG.warning(
                "recording_policy_decode reason=recording_policy_recorded_alias"
            )
            _RECORDED_ALIAS_WARNED = True
        value = RecordingPolicy.REPLAY.value
    try:
        return RecordingPolicy(value)
    except ValueError as exc:
        raise RunnerSerializationError(
            "invalid_model", f"{path}.recording_policy"
        ) from exc


def _encode_provider(value: RunnerProviderSettings) -> dict[str, Any]:
    return {
        "adapter_kind": value.adapter_kind.value,
        "exact_reproducibility": value.exact_reproducibility.value,
        "max_header_bytes": value.max_header_bytes,
        "max_output_tokens": value.max_output_tokens,
        "max_request_bytes": value.max_request_bytes,
        "max_response_bytes": value.max_response_bytes,
        "model": value.model,
        "per_attempt_timeout_seconds": value.per_attempt_timeout_seconds,
        "provider_seed": value.provider_seed,
        "recording_policy": value.recording_policy.value,
        "retry_count": value.retry_count,
        "send_correlation_header": value.send_correlation_header,
        "settings_version": value.settings_version,
        "stop_sequences": list(value.stop_sequences),
        "structured_output_mode": value.structured_output_mode.value,
        "temperature": value.temperature,
        "top_p": value.top_p,
        "total_deadline_seconds": value.total_deadline_seconds,
    }


def _decode_provider(data: dict[str, Any], *, path: str) -> RunnerProviderSettings:
    required = {
        "adapter_kind",
        "model",
        "structured_output_mode",
        "temperature",
        "top_p",
        "provider_seed",
        "max_output_tokens",
        "stop_sequences",
        "retry_count",
        "per_attempt_timeout_seconds",
        "total_deadline_seconds",
        "max_request_bytes",
        "max_response_bytes",
        "max_header_bytes",
        "send_correlation_header",
        "recording_policy",
        "exact_reproducibility",
        "settings_version",
    }
    _require_keys(data, required, path=path)
    if any(key in data for key in ("api_key", "base_url", "endpoint", "authorization")):
        raise RunnerSerializationError("credentials_forbidden", path)
    stops_raw = data["stop_sequences"]
    if not isinstance(stops_raw, list):
        raise RunnerSerializationError("invalid_array", f"{path}.stop_sequences")
    stops: list[str] = []
    for index, item in enumerate(stops_raw):
        if not isinstance(item, str):
            raise RunnerSerializationError(
                "invalid_string", f"{path}.stop_sequences[{index}]"
            )
        stops.append(item)
    model = data["model"]
    if model is not None and not isinstance(model, str):
        raise RunnerSerializationError("invalid_string", f"{path}.model")
    max_output = data["max_output_tokens"]
    provider_seed = data["provider_seed"]
    try:
        return RunnerProviderSettings(
            adapter_kind=ProviderAdapterKind(
                _str_field(data, "adapter_kind", path=path)
            ),
            model=model,
            structured_output_mode=StructuredOutputMode(
                _str_field(data, "structured_output_mode", path=path)
            ),
            temperature=_optional_float(data, "temperature", path=path),
            top_p=_optional_float(data, "top_p", path=path),
            provider_seed=(
                None
                if provider_seed is None
                else _nonneg_int_field(data, "provider_seed", path=path)
            ),
            max_output_tokens=(
                None
                if max_output is None
                else _nonneg_int_field(data, "max_output_tokens", path=path)
            ),
            stop_sequences=tuple(stops),
            retry_count=_nonneg_int_field(data, "retry_count", path=path),
            per_attempt_timeout_seconds=_require_positive_number_field(
                data, "per_attempt_timeout_seconds", path=path
            ),
            total_deadline_seconds=_optional_float(
                data, "total_deadline_seconds", path=path
            ),
            max_request_bytes=_nonneg_int_field(data, "max_request_bytes", path=path),
            max_response_bytes=_nonneg_int_field(data, "max_response_bytes", path=path),
            max_header_bytes=_nonneg_int_field(data, "max_header_bytes", path=path),
            send_correlation_header=_bool_field(
                data, "send_correlation_header", path=path
            ),
            recording_policy=_decode_recording_policy(
                _str_field(data, "recording_policy", path=path),
                path=path,
            ),
            exact_reproducibility=ExactReproducibilityMode(
                _str_field(data, "exact_reproducibility", path=path)
            ),
            settings_version=_str_field(data, "settings_version", path=path),
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


_RUNNER_ROOT_KEYS_LEGACY: Final[set[str]] = {
    "schema_version",
    "derivation_version",
    "seed",
    "stochastic_identity",
    "scenario",
    "agents",
    "stop_policy",
    "mortality_mode",
    "mortality_policy_version",
    "cognition_failure_policy",
    "provider",
    "persistence",
    "experiment",
}
_RUNNER_ROOT_KEYS_V3: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_LEGACY,
    "capability_flags",
}
_RUNNER_ROOT_KEYS_V4: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V3,
    "cognition_trace",
}
_RUNNER_ROOT_KEYS_V14: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V4,
    "environmental_dynamics",
}
_RUNNER_ROOT_KEYS_V23: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V4,
    "v3_capability_flags",
}
_RUNNER_ROOT_KEYS_V23_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V14,
    "v3_capability_flags",
}
_RUNNER_ROOT_KEYS_V24: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V23,
    "population_lifecycle",
}
_RUNNER_ROOT_KEYS_V24_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V23_WITH_DYNAMICS,
    "population_lifecycle",
}
_RUNNER_ROOT_KEYS_V25: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V24,
    "new_agent_initialization",
}
_RUNNER_ROOT_KEYS_V25_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V24_WITH_DYNAMICS,
    "new_agent_initialization",
}
_RUNNER_ROOT_KEYS_V26: Final[set[str]] = set(_RUNNER_ROOT_KEYS_V25)
_RUNNER_ROOT_KEYS_V26_WITH_DYNAMICS: Final[set[str]] = set(
    _RUNNER_ROOT_KEYS_V25_WITH_DYNAMICS
)
_RUNNER_ROOT_KEYS_V27_KINSHIP_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V23,
    "kinship",
}
_RUNNER_ROOT_KEYS_V27_KINSHIP_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V23_WITH_DYNAMICS,
    "kinship",
}
_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V26,
    "kinship",
}
_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V26_WITH_DYNAMICS,
    "kinship",
}
_RUNNER_ROOT_KEYS_V28_KINSHIP_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_KINSHIP_ONLY,
}
_RUNNER_ROOT_KEYS_V28_KINSHIP_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_KINSHIP_ONLY_WITH_DYNAMICS,
}
_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE,
    "dependency_care",
}
_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE_AND_DYNAMICS,
    "dependency_care",
}
_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V26,
    "dependency_care",
}
_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V26_WITH_DYNAMICS,
    "dependency_care",
}
_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE,
    "developmental_learning",
}
_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_AND_DYNAMICS,
    "developmental_learning",
}
_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP,
    "developmental_learning",
}
_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "developmental_learning",
}
_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE,
    "developmental_learning",
}
_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE_AND_DYNAMICS,
    "developmental_learning",
}
_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V26,
    "developmental_learning",
}
_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V26_WITH_DYNAMICS,
    "developmental_learning",
}
# v30 = v29 accepted roots U mentorship; developmental_learning optional on v30.
_RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_AND_DYNAMICS,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_NO_KINSHIP,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_AND_DYNAMICS,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE_AND_DYNAMICS,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V26,
    "mentorship",
}
_RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V26_WITH_DYNAMICS,
    "mentorship",
}
# v31 = v30 accepted roots U cultural_feature_provenance; mentorship optional on v31.
_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE_NO_KINSHIP,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "cultural_feature_provenance",
}
# v31 without mentorship = v29 roots U cultural_feature_provenance
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_NO_KINSHIP,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[  # noqa: E501
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE_AND_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V26,
    "cultural_feature_provenance",
}
_V31_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V26_WITH_DYNAMICS,
    "cultural_feature_provenance",
}
# Cultural-only (no lifecycle/init) +/- kinship +/- dynamics
_RUNNER_ROOT_KEYS_V31_CULTURAL_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V23,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_CULTURAL_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V23_WITH_DYNAMICS,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_CULTURAL_KINSHIP_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_KINSHIP_ONLY,
    "cultural_feature_provenance",
}
_RUNNER_ROOT_KEYS_V31_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V27_KINSHIP_ONLY_WITH_DYNAMICS,
    "cultural_feature_provenance",
}
# v32 = v31 accepted roots U historical_memory_layers
_RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_NO_KINSHIP,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[  # noqa: E501
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[  # noqa: E501
    set[str]
] = {
    *_V31_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_CULTURAL_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_CULTURAL_ONLY,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_CULTURAL_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_CULTURAL_ONLY_WITH_DYNAMICS,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_CULTURAL_KINSHIP_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_CULTURAL_KINSHIP_ONLY,
    "historical_memory_layers",
}
_RUNNER_ROOT_KEYS_V32_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS,
    "historical_memory_layers",
}
# v33 = v32 accepted roots U durable_records (layers present)
# v33 no-layers = v31 accepted roots U durable_records (layers absent)
_RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_LAYERS_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_LIFECYCLE_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_LAYERS_LIFECYCLE_NO_KIN: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_NO_KINSHIP,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_LIFECYCLE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_LAYERS_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_CARE_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_LAYERS_NO_CARE_NO_KIN: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_CARE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE,
    "durable_records",
}
_V33_NO_LAYERS_NO_DEV_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_DEV_LIFECYCLE_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE,
    "durable_records",
}
_V33_NO_LAYERS_NO_DEV_NO_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_DEV_NO_CARE_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_LIFECYCLE_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_CARE_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "durable_records",
}
_V33_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV: Final[set[str]] = {
    *_V31_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_CULTURAL_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_CULTURAL_ONLY,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_LAYERS_CULTURAL_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_CULTURAL_ONLY,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_CULTURAL_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_CULTURAL_ONLY_WITH_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_LAYERS_CULTURAL_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_CULTURAL_ONLY_WITH_DYNAMICS,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_CULTURAL_KINSHIP_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_CULTURAL_KINSHIP_ONLY,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_NO_LAYERS_CULTURAL_KINSHIP_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_CULTURAL_KINSHIP_ONLY,
    "durable_records",
}
_RUNNER_ROOT_KEYS_V33_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V32_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS,
    "durable_records",
}
_V33_NO_LAYERS_CULTURAL_KINSHIP_ENV: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V31_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS,
    "durable_records",
}
# v34 = v33 accepted roots U knowledge_repositories
# v34 no-layers = v33 no-layers accepted roots U knowledge_repositories
_RUNNER_ROOT_KEYS_V34_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_LAYERS_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_LAYERS_WITH_LIFECYCLE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_LIFECYCLE_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_LIFECYCLE_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE_NO_KINSHIP,
    "knowledge_repositories",
}
_V34_NO_LAYERS_LIFECYCLE_NO_KIN: Final[set[str]] = {
    *_V33_NO_LAYERS_LIFECYCLE_NO_KIN,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_LIFECYCLE_NO_KIN_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_LIFECYCLE_NO_KIN_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_LAYERS_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_LAYERS_NO_DEPENDENCY_CARE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_CARE_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_CARE_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_CARE_NO_KIN: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_CARE_NO_KIN,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_CARE_NO_KIN_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_CARE_NO_KIN_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_LAYERS_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_DEV_LIFECYCLE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_DEV_LIFECYCLE_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_DEV_LIFECYCLE_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_LAYERS_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_DEV_NO_CARE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_DEV_NO_CARE_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_DEV_NO_CARE_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_LIFECYCLE: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_LIFECYCLE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_LIFECYCLE_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_LIFECYCLE_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_CARE: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_CARE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_CARE_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_CARE_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN,
    "knowledge_repositories",
}
_V34_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV: Final[set[str]] = {
    *_V33_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_ENV: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP: Final[
    set[str]
] = {
    *_RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN,
    "knowledge_repositories",
}
_V34_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV: Final[set[str]] = {
    *_V33_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV,
    "knowledge_repositories",
}
_V34_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV: Final[set[str]] = {
    *_V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_CULTURAL_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_CULTURAL_ONLY,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_LAYERS_CULTURAL_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_LAYERS_CULTURAL_ONLY,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_CULTURAL_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_CULTURAL_ONLY_WITH_DYNAMICS,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_LAYERS_CULTURAL_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_LAYERS_CULTURAL_ONLY_WITH_DYNAMICS,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_CULTURAL_KINSHIP_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_CULTURAL_KINSHIP_ONLY,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_LAYERS_CULTURAL_KINSHIP_ONLY: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_NO_LAYERS_CULTURAL_KINSHIP_ONLY,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_RUNNER_ROOT_KEYS_V33_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS,
    "knowledge_repositories",
}
_RUNNER_ROOT_KEYS_V34_NO_LAYERS_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS: Final[set[str]] = {
    *_V33_NO_LAYERS_CULTURAL_KINSHIP_ENV,
    "knowledge_repositories",
}


def _v34_family_root_keys(
    *,
    has_lifecycle: bool,
    has_kinship: bool,
    has_dynamics: bool,
    has_dependency_care: bool,
    has_developmental: bool,
    has_mentorship: bool,
    has_layers: bool,
) -> set[str]:
    """Select the v34 accepted root-key set for optional sibling dimensions."""
    if has_lifecycle:
        if has_mentorship:
            if has_developmental:
                if has_dependency_care:
                    if has_kinship:
                        chosen = (
                            (
                                _RUNNER_ROOT_KEYS_V34_WITH_LIFECYCLE_AND_DYNAMICS
                                if has_layers
                                else _V34_NO_LAYERS_LIFECYCLE_DYNAMICS
                            )
                            if has_dynamics
                            else (
                                _RUNNER_ROOT_KEYS_V34_WITH_LIFECYCLE
                                if has_layers
                                else _RUNNER_ROOT_KEYS_V34_NO_LAYERS_WITH_LIFECYCLE
                            )
                        )
                    else:
                        chosen = (
                            (
                                _RUNNER_ROOT_KEYS_V34_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                                if has_layers
                                else _V34_NO_LAYERS_LIFECYCLE_NO_KIN_DYNAMICS
                            )
                            if has_dynamics
                            else (
                                _RUNNER_ROOT_KEYS_V34_WITH_LIFECYCLE_NO_KINSHIP
                                if has_layers
                                else _V34_NO_LAYERS_LIFECYCLE_NO_KIN
                            )
                        )
                elif has_kinship:
                    chosen = (
                        (
                            _RUNNER_ROOT_KEYS_V34_NO_DEPENDENCY_CARE_AND_DYNAMICS
                            if has_layers
                            else _V34_NO_LAYERS_NO_CARE_DYNAMICS
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V34_NO_DEPENDENCY_CARE
                            if has_layers
                            else _RUNNER_ROOT_KEYS_V34_NO_LAYERS_NO_DEPENDENCY_CARE
                        )
                    )
                else:
                    chosen = (
                        (
                            _RUNNER_ROOT_KEYS_V34_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                            if has_layers
                            else _V34_NO_LAYERS_NO_CARE_NO_KIN_DYNAMICS
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V34_NO_DEPENDENCY_CARE_NO_KINSHIP
                            if has_layers
                            else _V34_NO_LAYERS_NO_CARE_NO_KIN
                        )
                    )
            elif has_dependency_care:
                if has_kinship:
                    chosen = (
                        (
                            _RUNNER_ROOT_KEYS_V34_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS
                            if has_layers
                            else _V34_NO_LAYERS_NO_DEV_LIFECYCLE_DYNAMICS
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V34_NO_DEV_WITH_LIFECYCLE
                            if has_layers
                            else _RUNNER_ROOT_KEYS_V34_NO_LAYERS_NO_DEV_WITH_LIFECYCLE
                        )
                    )
                else:
                    chosen = (
                        (
                            _RUNNER_ROOT_KEYS_V34_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                            if has_layers
                            else _V34_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN_DYNAMICS
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V34_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP
                            if has_layers
                            else _V34_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN
                        )
                    )
            elif has_kinship:
                chosen = (
                    (
                        _RUNNER_ROOT_KEYS_V34_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS
                        if has_layers
                        else _V34_NO_LAYERS_NO_DEV_NO_CARE_DYNAMICS
                    )
                    if has_dynamics
                    else (
                        _RUNNER_ROOT_KEYS_V34_NO_DEV_NO_DEPENDENCY_CARE
                        if has_layers
                        else _RUNNER_ROOT_KEYS_V34_NO_LAYERS_NO_DEV_NO_DEPENDENCY_CARE
                    )
                )
            else:
                chosen = (
                    (
                        _RUNNER_ROOT_KEYS_V34_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                        if has_layers
                        else _V34_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN_DYNAMICS
                    )
                    if has_dynamics
                    else (
                        _RUNNER_ROOT_KEYS_V34_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP
                        if has_layers
                        else _V34_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN
                    )
                )
        elif has_developmental:
            if has_dependency_care:
                if has_kinship:
                    chosen = (
                        (
                            _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS
                            if has_layers
                            else _V34_NO_LAYERS_NO_MENTOR_LIFECYCLE_DYNAMICS
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_WITH_LIFECYCLE
                            if has_layers
                            else _V34_NO_LAYERS_NO_MENTOR_LIFECYCLE
                        )
                    )
                else:
                    chosen = (
                        (
                            _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                            if has_layers
                            else _V34_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN_DYNAMICS
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP
                            if has_layers
                            else _V34_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN
                        )
                    )
            elif has_kinship:
                chosen = (
                    (
                        _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS
                        if has_layers
                        else _V34_NO_LAYERS_NO_MENTOR_NO_CARE_DYNAMICS
                    )
                    if has_dynamics
                    else (
                        _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEPENDENCY_CARE
                        if has_layers
                        else _V34_NO_LAYERS_NO_MENTOR_NO_CARE
                    )
                )
            else:
                chosen = (
                    (
                        _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                        if has_layers
                        else _V34_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN_DYNAMICS
                    )
                    if has_dynamics
                    else (
                        _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP
                        if has_layers
                        else _V34_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN
                    )
                )
        elif has_dependency_care:
            if has_kinship:
                chosen = (
                    (
                        _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS
                        if has_layers
                        else _V34_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_DYNAMICS
                    )
                    if has_dynamics
                    else (
                        _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE
                        if has_layers
                        else _V34_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE
                    )
                )
            else:
                chosen = (
                    (
                        _V34_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV
                        if has_layers
                        else _V34_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV
                    )
                    if has_dynamics
                    else (
                        _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP
                        if has_layers
                        else _V34_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN
                    )
                )
        elif has_kinship:
            chosen = (
                (
                    _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS
                    if has_layers
                    else _V34_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_ENV
                )
                if has_dynamics
                else (
                    _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE
                    if has_layers
                    else _V34_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE
                )
            )
        else:
            chosen = (
                (
                    _V34_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV
                    if has_layers
                    else _V34_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV
                )
                if has_dynamics
                else (
                    _RUNNER_ROOT_KEYS_V34_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP
                    if has_layers
                    else _V34_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN
                )
            )
    elif has_kinship:
        chosen = (
            (
                _RUNNER_ROOT_KEYS_V34_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS
                if has_layers
                else _RUNNER_ROOT_KEYS_V34_NO_LAYERS_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS
            )
            if has_dynamics
            else (
                _RUNNER_ROOT_KEYS_V34_CULTURAL_KINSHIP_ONLY
                if has_layers
                else _RUNNER_ROOT_KEYS_V34_NO_LAYERS_CULTURAL_KINSHIP_ONLY
            )
        )
    else:
        chosen = (
            (
                _RUNNER_ROOT_KEYS_V34_CULTURAL_ONLY_WITH_DYNAMICS
                if has_layers
                else _RUNNER_ROOT_KEYS_V34_NO_LAYERS_CULTURAL_ONLY_WITH_DYNAMICS
            )
            if has_dynamics
            else (
                _RUNNER_ROOT_KEYS_V34_CULTURAL_ONLY
                if has_layers
                else _RUNNER_ROOT_KEYS_V34_NO_LAYERS_CULTURAL_ONLY
            )
        )
    return set(chosen)


def _v35_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v34 roots plus genealogy; omit absent durable/repository channels."""
    keys = _v34_family_root_keys(
        has_lifecycle="population_lifecycle" in data,
        has_kinship="kinship" in data,
        has_dynamics="environmental_dynamics" in data,
        has_dependency_care="dependency_care" in data,
        has_developmental="developmental_learning" in data,
        has_mentorship="mentorship" in data,
        has_layers="historical_memory_layers" in data,
    )
    keys.add("knowledge_genealogy")
    if "durable_records" not in data:
        keys.discard("durable_records")
    if "knowledge_repositories" not in data:
        keys.discard("knowledge_repositories")
    return keys


def _v36_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v35 family roots U bounded_experimentation; genealogy optional."""
    keys = _v35_family_root_keys(data)
    if "knowledge_genealogy" not in data:
        keys.discard("knowledge_genealogy")
    keys.add("bounded_experimentation")
    return keys


def _v38_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v37 family roots U possession_succession; cultural siblings optional."""
    keys = _v37_family_root_keys(data)
    for name in (
        "technique_lifecycle",
        "knowledge_genealogy",
        "cultural_feature_provenance",
    ):
        if name not in data:
            keys.discard(name)
    keys.add("possession_succession")
    return keys


def _v39_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v38 family roots U structured_commitments; possession stays optional."""
    keys = _v38_family_root_keys(data)
    if "possession_succession" not in data:
        keys.discard("possession_succession")
    keys.add("structured_commitments")
    return keys


def _v40_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v39 family roots U subjective_valuation; commitments stay optional."""
    keys = _v39_family_root_keys(data)
    if "structured_commitments" not in data:
        keys.discard("structured_commitments")
    keys.add("subjective_valuation")
    return keys


def _v41_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v40 family roots U resource_exchange_profile; valuation stays required."""
    keys = _v40_family_root_keys(data)
    keys.add("resource_exchange_profile")
    return keys


def _v42_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v41 family roots U collective_projects; valuation and profile stay optional."""
    keys = _v41_family_root_keys(data)
    if "subjective_valuation" not in data:
        keys.discard("subjective_valuation")
    if "resource_exchange_profile" not in data:
        keys.discard("resource_exchange_profile")
    keys.add("collective_projects")
    return keys


def _v43_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v42 family roots U public_goods; collective_projects stays required."""
    keys = _v42_family_root_keys(data)
    keys.add("public_goods")
    return keys


def _v44_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V43 family plus required migration and optional prior siblings."""
    keys = _v43_family_root_keys(data)
    if "public_goods" not in data:
        keys.discard("public_goods")
    if "collective_projects" not in data:
        keys.discard("collective_projects")
    keys.add("regions_migration")
    return keys


def _v45_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V44 family plus required cultural_contact sibling."""
    keys = _v44_family_root_keys(data)
    keys.add("cultural_contact")
    return keys


def _v46_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """Mode-only increment: reuse the active lower family root."""
    if "cultural_contact" in data:
        return _v45_family_root_keys(data)
    if "regions_migration" in data:
        return _v44_family_root_keys(data)
    if "public_goods" in data:
        return _v43_family_root_keys(data)
    if "collective_projects" in data:
        return _v42_family_root_keys(data)
    if "resource_exchange_profile" in data:
        return _v41_family_root_keys(data)
    if "subjective_valuation" in data:
        return _v40_family_root_keys(data)
    if "structured_commitments" in data:
        return _v39_family_root_keys(data)
    if "possession_succession" in data:
        return _v38_family_root_keys(data)
    if "technique_lifecycle" in data:
        return _v37_family_root_keys(data)
    if "bounded_experimentation" in data:
        return _v36_family_root_keys(data)
    if "knowledge_genealogy" in data:
        return _v35_family_root_keys(data)
    if "knowledge_repositories" in data:
        return _v34_family_root_keys(
            has_lifecycle="population_lifecycle" in data,
            has_kinship="kinship" in data,
            has_dynamics="environmental_dynamics" in data,
            has_dependency_care="dependency_care" in data,
            has_developmental="developmental_learning" in data,
            has_mentorship="mentorship" in data,
            has_layers="historical_memory_layers" in data,
        )
    if "new_agent_initialization" in data:
        return _RUNNER_ROOT_KEYS_V25
    if "v3_capability_flags" in data:
        if "environmental_dynamics" in data:
            return _RUNNER_ROOT_KEYS_V23_WITH_DYNAMICS
        return _RUNNER_ROOT_KEYS_V23
    if "environmental_dynamics" in data:
        return _RUNNER_ROOT_KEYS_V14
    return _RUNNER_ROOT_KEYS_V4


def _v47_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """Mode-only increment: reuse the active lower family root."""
    return _v46_family_root_keys(data)


def _v48_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v47 family roots plus v48 and any optional cultural siblings present."""
    keys = set(_v47_family_root_keys(data))
    keys.add("generational_narratives")
    for name in (
        "cultural_feature_provenance",
        "durable_records",
        "historical_memory_layers",
        "knowledge_repositories",
        "knowledge_genealogy",
        "technique_lifecycle",
        "bounded_experimentation",
        "mentorship",
        "developmental_learning",
        "dependency_care",
        "kinship",
        "population_lifecycle",
        "new_agent_initialization",
        "regions_migration",
        "cultural_contact",
    ):
        if name in data:
            keys.add(name)
    return keys


def _v49_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """Mode-only increment: v48 roots, with narratives only when present."""
    keys = _v48_family_root_keys(data)
    if "generational_narratives" not in data:
        keys.discard("generational_narratives")
    return keys


def _v50_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """Mode-only increment: v50 reuses the v49 family roots exactly."""
    return _v49_family_root_keys(data)


def _v51_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """Mode-only increment: v51 reuses the v50 family roots exactly."""
    return _v50_family_root_keys(data)


def _v52_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """Mode-only increment: v52 reuses the v51 family roots exactly."""
    return _v51_family_root_keys(data)


def _v53_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """Mode-only increment: v53 reuses the v52 family roots exactly."""
    return _v52_family_root_keys(data)


def _v54_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """Mode-only increment: v54 reuses the v53 family roots exactly."""
    return _v53_family_root_keys(data)


def _v55_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """Generational sibling over the selected lower feature family.

    v55 has no universal lower root: the existing active family is selected
    exactly as for v54, then the required population/initialization/flag
    siblings and the new ``generational_run`` sibling are required. Older
    optional root objects keep their omission semantics; only children of
    ``generational_run`` use explicit nulls.
    """
    lowered = {key: value for key, value in data.items() if key != "generational_run"}
    keys = set(_v49_family_root_keys(lowered))
    if "environmental_dynamics" in data:
        keys.add("environmental_dynamics")
    keys.update(
        {
            "v3_capability_flags",
            "population_lifecycle",
            "new_agent_initialization",
            "generational_run",
        }
    )
    return keys


def _v56_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V4 scaffolding: the active v55 family plus a mandatory V4 flag sibling.

    ``runner-config-v56`` does not require a generational run, so v55's mandatory
    population/initialization siblings stay tied to their actual presence.
    """
    lowered = {key: value for key, value in data.items() if key != "generational_run"}
    keys = _v55_family_root_keys(lowered)
    for optional in (
        "generational_run",
        "population_lifecycle",
        "new_agent_initialization",
        "environmental_dynamics",
    ):
        if optional not in data:
            keys.discard(optional)
    keys.add("v4_capability_flags")
    return keys


def _v57_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V4-29: the exact v56 family plus one mandatory measurement sibling."""
    keys = _v56_family_root_keys(data)
    keys.add("measurement_instruments")
    return keys


def _v58_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V4-34: the exact v56 family plus mandatory disease; instruments optional."""
    keys = _v56_family_root_keys(data)
    keys.add("disease_mechanics")
    if "measurement_instruments" in data:
        keys.add("measurement_instruments")
    return keys


def _v59_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V4-35: the v58 disease family plus mandatory medical beliefs."""
    keys = _v58_family_root_keys(data)
    keys.add("medical_beliefs")
    return keys


def _v60_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V4-36: v56 family plus mandatory ecology; inherited siblings optional."""
    keys = _v56_family_root_keys(data)
    keys.add("ecological_resources")
    keys.add("environmental_dynamics")
    for optional in (
        "measurement_instruments",
        "disease_mechanics",
        "medical_beliefs",
    ):
        if optional in data:
            keys.add(optional)
    return keys


def _v61_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V4-37: v60 ecology family plus mandatory overexploitation."""
    keys = _v60_family_root_keys(data)
    keys.add("overexploitation")
    return keys


def _v62_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V4-38: v61 overexploitation family plus mandatory commons_governance."""
    keys = _v61_family_root_keys(data)
    keys.add("commons_governance")
    return keys


def _v63_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """V4-39: v60 ecology family plus mandatory disasters; optional siblings."""
    keys = _v60_family_root_keys(data)
    keys.add("disasters")
    if "overexploitation" in data:
        keys.add("overexploitation")
    if "commons_governance" in data:
        keys.add("commons_governance")
    return keys


def _v37_family_root_keys(data: Mapping[str, Any]) -> set[str]:
    """v36 roots plus technique lifecycle; genealogy remains required."""
    keys = _v36_family_root_keys(data)
    if "bounded_experimentation" not in data:
        keys.discard("bounded_experimentation")
    keys.add("knowledge_genealogy")
    keys.add("technique_lifecycle")
    return keys


_POSSESSION_SUCCESSION_KEYS: Final[set[str]] = {
    "policy_id",
    "custody_mechanism",
}

_STRUCTURED_COMMITMENTS_KEYS: Final[set[str]] = {
    "horizon_ticks",
    "max_open_interpretations",
    "policy_id",
}

_SUBJECTIVE_VALUATION_KEYS: Final[set[str]] = {
    "horizon_ticks",
    "max_bundle",
    "policy_id",
}

_RESOURCE_EXCHANGE_PROFILE_KEYS: Final[set[str]] = {
    "acceptance_window_ticks",
    "policy_id",
}

_REGIONS_MIGRATION_KEYS: Final[set[str]] = {
    "regions",
    "location_regions",
    "routes",
    "max_arrival_wait_ticks",
    "residence_min_ticks",
    "destination_memory_limit",
    "destination_hop_limit",
    "cognition_mode",
}

_COLLECTIVE_PROJECTS_KEYS: Final[set[str]] = {
    "idle_ticks",
    "policy_id",
}

_PUBLIC_GOODS_KEYS: Final[set[str]] = {
    "decay_millis",
    "policy_id",
}


_TECHNIQUE_LIFECYCLE_KEYS: Final[set[str]] = {
    "policy_id",
    "diffusion_window_ticks",
    "rare_max",
    "rediscovery_latch_ticks",
    "material_anchors",
}
_TECHNIQUE_MATERIAL_ANCHOR_KEYS: Final[set[str]] = {"content_key", "recipe_id"}


_BOUNDED_EXPERIMENTATION_KEYS: Final[set[str]] = {
    "policy_id",
    "max_hypotheses",
    "max_trials_per_tick",
    "repeat_threshold",
    "learn_into_genealogy",
    "allow_provider",
    "laws",
}
_EXPERIMENT_LAW_KEYS: Final[set[str]] = {
    "operator",
    "operand_a_kind",
    "operand_b_kind",
    "process_token",
    "outcome_class",
    "delta",
    "product_id",
    "harm_band",
    "public_technique_token",
}


_KNOWLEDGE_GENEALOGY_KEYS: Final[set[str]] = {
    "knowledge_genealogy_mode",
    "lineage_policy",
    "mutation_policy",
    "uptake_compose",
    "query_policy",
    "enabled_kinds",
    "applicability",
    "max_evidence_refs",
    "rng_namespace",
}
_KNOWLEDGE_GENEALOGY_LINEAGE_POLICY_KEYS: Final[set[str]] = {
    "max_entries_per_owner",
    "max_parent_ids",
    "max_hop_depth",
    "allow_multi_parent",
}
_KNOWLEDGE_GENEALOGY_MUTATION_POLICY_KEYS: Final[set[str]] = {
    "allow_mutation",
    "allow_combination",
    "mutation_distance_threshold",
    "max_token_edits",
    "mutation_requires_evidence",
    "min_token_overlap",
    "require_combination_distinct_roots",
}
_KNOWLEDGE_GENEALOGY_UPTAKE_COMPOSE_KEYS: Final[set[str]] = {
    "teaching",
    "imitation",
    "written_record",
    "reconstruction",
    "developmental",
    "independent_discovery",
}
_KNOWLEDGE_GENEALOGY_QUERY_POLICY_KEYS: Final[set[str]] = {
    "max_query_depth",
    "include_dead_holders",
    "independent_root_match",
}
_KNOWLEDGE_GENEALOGY_FORBIDDEN_ALIASES: Final[set[str]] = {
    "global_technique_registry",
    "society_encyclopedia",
    "true_method_catalog",
    "knowledge_pack",
    "parent_technique_copy",
    "technique_pack",
    "GlobalTechniqueRegistry",
    "GlobalKnowledge",
    "TechniqueRegistry",
    "technique_must_spread",
    "true_method_restored",
    "independent_discovery_forced",
}


_KNOWLEDGE_REPOSITORIES_KEYS: Final[set[str]] = {
    "knowledge_repositories_mode",
    "access_policy",
    "capacity_policy",
    "maintenance_policy",
    "index_policy",
    "perception_mode",
    "rng_namespace",
}
_KNOWLEDGE_REPOSITORIES_ACCESS_KEYS: Final[set[str]] = {
    "default_access_mode",
    "deposit_requires_colocation",
    "retrieve_requires_colocation",
    "founder_list_survives_death",
}
_KNOWLEDGE_REPOSITORIES_CAPACITY_KEYS: Final[set[str]] = {
    "max_repositories",
    "max_members_per_repository",
    "max_index_entries",
}
_KNOWLEDGE_REPOSITORIES_MAINTENANCE_KEYS: Final[set[str]] = {
    "neglect_ticks",
    "allow_destruction",
    "inaccessible_blocks_access",
    "neglect_corrupts_index",
}
_KNOWLEDGE_REPOSITORIES_INDEX_KEYS: Final[set[str]] = {
    "index_optional",
    "max_entries_per_index_op",
    "allow_corrupt_entries",
}
_KNOWLEDGE_REPOSITORIES_FORBIDDEN_ALIASES: Final[set[str]] = {
    "library_institution",
    "global_archive",
    "society_library",
    "canonical_catalog",
    "true_history_index",
    "library",
    "archive",
    "sacred",
    "family_records",
    "trade_ledger",
    "librarian",
    "archivist",
    "library_must_form",
    "archive_must_persist",
    "true_catalog_restored",
}

_DURABLE_RECORDS_KEYS: Final[set[str]] = {
    "durable_records_mode",
    "enabled_genres",
    "copy_fidelity_policy",
    "integrity_policy",
    "annotation_policy",
    "lineage_policy",
    "perception_mode",
    "rng_namespace",
}
_DURABLE_COPY_FIDELITY_KEYS: Final[set[str]] = {
    "default_fidelity",
    "max_mark_edits",
    "max_relation_edits",
    "preserve_genre",
    "copy_requires_hold_or_colocation",
}
_DURABLE_INTEGRITY_KEYS: Final[set[str]] = {
    "allow_damage",
    "allow_partial_loss",
    "tombstone_on_destroy",
    "partial_loss_min_marks_remaining",
}
_DURABLE_ANNOTATION_KEYS: Final[set[str]] = {
    "max_annotations_per_record",
    "annotations_survive_author_death",
}
_DURABLE_LINEAGE_KEYS: Final[set[str]] = {
    "max_copy_generation",
    "track_source_on_edit",
    "destroyed_parent_blocks_copy",
}
_DURABLE_RECORDS_FORBIDDEN_ALIASES: Final[set[str]] = {
    "canonical_archive",
    "true_history",
    "society_library",
    "verified_archive",
    "meaning",
    "interpretation",
    "truth",
    "verified",
    "canonical_history",
    "archive_must_persist",
    "true_history_restored",
}

_HISTORICAL_MEMORY_LAYERS_KEYS: Final[set[str]] = {
    "mode",
    "max_communicative_hops",
    "witness_definition",
    "include_narrative_lineage",
    "include_cultural_features",
    "include_artifact_edges",
    "include_teaching_edges",
    "generation_distance_weight",
    "query_event_selector",
    "transition_tick_resolution",
    "applicability",
}
_HISTORICAL_MEMORY_FORBIDDEN_ALIASES: Final[set[str]] = {
    "inject_into_agents",
    "label_agent_memories",
    "assmann_cognition_mode",
    "auto_layer_beliefs",
    "assmann_label_for_agent",
    "agent_memory_class",
    "self_knowledge_layer",
    "lived_experience_flag",
    "living_memory",
    "communicative_memory",
    "cultural_memory",
    "society_memory_tier",
}
_CULTURAL_FEATURE_PROVENANCE_KEYS: Final[set[str]] = {
    "enabled_feature_kinds",
    "enabled_provenance_channels",
    "mutation_policy",
    "recombination_policy",
    "uptake_compose",
    "bias_policy",
    "cultural_feature_mode",
    "max_beliefs_per_owner",
    "max_evidence_refs",
    "applicability",
}
_CULTURAL_FEATURE_MUTATION_POLICY_KEYS: Final[set[str]] = {
    "allow_mutation",
    "mutation_requires_evidence",
    "max_token_edits",
    "rng_namespace",
}
_CULTURAL_FEATURE_RECOMBINATION_POLICY_KEYS: Final[set[str]] = {
    "allow_recombination",
    "max_parents",
    "min_token_overlap",
}
_CULTURAL_FEATURE_UPTAKE_COMPOSE_KEYS: Final[set[str]] = {
    "naming",
    "narrative",
    "norms",
    "conventions",
    "teaching",
    "artifacts",
    "mentorship",
    "repositories",
}
_CULTURAL_FEATURE_BIAS_POLICY_KEYS: Final[set[str]] = {
    "mode",
    "communicate_weight",
    "content_affinity",
}
_MENTORSHIP_KEYS: Final[set[str]] = {
    "enabled_content_kinds",
    "bond_policy",
    "lineage_policy",
    "partner_bias",
    "mentorship_mode",
    "requires_teaching_interaction",
    "max_bonds_per_owner",
    "max_lineage_entries_per_owner",
    "applicability",
}
_MENTORSHIP_BOND_POLICY_KEYS: Final[set[str]] = {
    "form_after_successful_acts",
    "min_trust",
    "reinforce_on_learning_evidence",
    "decay_per_tick",
    "offer_window_extend",
    "symmetric",
}
_MENTORSHIP_LINEAGE_POLICY_KEYS: Final[set[str]] = {
    "max_hop_depth",
    "record_attempts",
    "allow_learner_mutation",
    "mutation_requires_evidence",
    "confidence_inherit_mode",
}
_MENTORSHIP_PARTNER_BIAS_KEYS: Final[set[str]] = {
    "mode",
    "communicate_weight",
    "content_kind_affinity",
}
_DEVELOPMENTAL_LEARNING_KEYS: Final[set[str]] = {
    "enabled_domains",
    "enabled_sources",
    "domain_rates",
    "source_weights",
    "applicability",
    "cognitive_budget_coupling",
    "developmental_learning_mode",
    "learner_species_defaults_id",
    "max_entries_per_domain",
    "divergence_salt_policy",
}
_DEVELOPMENTAL_DOMAIN_RATE_KEYS: Final[set[str]] = {
    "base_rate",
    "stage_compose",
    "min_exposures",
    "confidence_floor",
}
_DEVELOPMENTAL_BUDGET_KEYS: Final[set[str]] = {
    "mode",
    "acquisition_cost_units",
    "degrade_policy",
}
_DEPENDENCY_CARE_KEYS: Final[set[str]] = {
    "enabled_needs",
    "need_policies",
    "care_action_policy",
    "perception_mode",
    "caregiving_cognition_mode",
}
_DEPENDENCY_CARE_NEED_POLICY_KEYS: Final[set[str]] = {
    "self_satisfy",
    "unmet_accrual_per_tick",
    "critical_threshold",
    "critical_consequence",
}
_DEPENDENCY_CARE_ACTION_POLICY_KEYS: Final[set[str]] = {
    "allow_feed",
    "allow_transport",
    "allow_help_safety",
    "allow_teach_learning",
    "require_colocated",
}
_DEPENDENCY_CARE_FORBIDDEN_KEYS: Final[set[str]] = {
    "love",
    "attention",
    "emotion",
    "parenting",
    "attachment",
    "sex",
    "fertility",
    "pregnancy",
    "lactation",
    "nanny",
    "guardian",
    "caregiver",
    "ward",
    "parent_id",
    "assigned_caregiver",
}
_KINSHIP_KEYS: Final[set[str]] = {
    "bootstrap_edges",
    "max_query_depth",
    "max_parents_per_child",
    "perception_mode",
    "admit_link_policy",
}
_KINSHIP_BOOTSTRAP_EDGE_KEYS: Final[set[str]] = {
    "parent_agent_id",
    "child_agent_id",
    "established_tick",
}
_KINSHIP_ADMIT_LINK_KEYS: Final[set[str]] = {
    "allow_parent_links_on_admit",
    "require_living_parent",
}
_KINSHIP_FORBIDDEN_KEYS: Final[set[str]] = {
    "affection",
    "trust",
    "loyalty",
    "obligation",
    "inheritance_rights",
    "group_id",
    "clan",
    "dynasty",
    "spouse",
    "mate",
    "sex",
    "fertility",
    "pregnancy",
}
_POPULATION_LIFECYCLE_KEYS: Final[set[str]] = {
    "lifespan_ticks",
    "stage_thresholds",
    "dependent_until_stage",
    "demographic_policy_id",
    "demographic_policy_params",
    "max_population",
    "natural_death_on_lifespan",
}
_POPULATION_LIFECYCLE_KEYS_V26: Final[set[str]] = {
    *_POPULATION_LIFECYCLE_KEYS,
    "stage_capability_effects",
    "gradual_aging",
    "lifespan_distribution",
}
_GRADUAL_AGING_KEYS: Final[set[str]] = {"intra_stage_interpolation"}
_LIFESPAN_DISTRIBUTION_KEYS: Final[set[str]] = {"distribution_id", "params"}
_STAGE_CAPABILITY_EFFECT_KEYS: Final[set[str]] = {
    "stage_id",
    "physical_capacity_factor",
    "learning_rate_factor",
    "fatigue_accrual_factor",
    "denied_command_kinds",
}
_STAGE_THRESHOLD_KEYS: Final[set[str]] = {
    "stage_id",
    "inclusive_max_age",
}
_CAPABILITY_FLAG_KEYS: Final[set[str]] = {
    "advanced_social_inference",
    "multi_hop_testimony_tracking",
    "predictive_world_model",
    "extended_self_model",
    "short_term_emotional_state",
}
_V3_CAPABILITY_FLAG_KEYS: Final[set[str]] = {
    "generational_population",
    "kinship_inheritance",
    "multi_polity_migration",
    "institutional_economy",
    "cultural_historical_memory",
}
_V4_CAPABILITY_FLAG_KEYS: Final[set[str]] = {
    "organizations",
    "formal_rules",
    "legal_disputes",
    "diplomacy",
    "organized_conflict",
    "infrastructure_networks",
    "supply_chains",
    "markets_credit",
    "science",
    "epidemics",
    "ecological_feedback",
    "disasters",
}
_COGNITION_TRACE_KEYS: Final[set[str]] = {
    "enabled",
    "detail",
    "sample_every_n_ticks",
    "max_bytes_per_invocation",
}


def _encode_capability_flags(flags: V2CapabilityFlags) -> dict[str, Any]:
    return {
        "advanced_social_inference": flags.advanced_social_inference,
        "multi_hop_testimony_tracking": flags.multi_hop_testimony_tracking,
        "predictive_world_model": flags.predictive_world_model,
        "extended_self_model": flags.extended_self_model,
        "short_term_emotional_state": flags.short_term_emotional_state,
    }


def _decode_capability_flags(
    data: Mapping[str, Any], *, path: str
) -> V2CapabilityFlags:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _CAPABILITY_FLAG_KEYS, path=path)
    try:
        return V2CapabilityFlags(
            advanced_social_inference=_bool_field(
                data, "advanced_social_inference", path=path
            ),
            multi_hop_testimony_tracking=_bool_field(
                data, "multi_hop_testimony_tracking", path=path
            ),
            predictive_world_model=_bool_field(
                data, "predictive_world_model", path=path
            ),
            extended_self_model=_bool_field(data, "extended_self_model", path=path),
            short_term_emotional_state=_bool_field(
                data, "short_term_emotional_state", path=path
            ),
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_v3_capability_flags(flags: V3CapabilityFlags) -> dict[str, Any]:
    return {
        "generational_population": flags.generational_population,
        "kinship_inheritance": flags.kinship_inheritance,
        "multi_polity_migration": flags.multi_polity_migration,
        "institutional_economy": flags.institutional_economy,
        "cultural_historical_memory": flags.cultural_historical_memory,
    }


def _decode_v3_capability_flags(
    data: Mapping[str, Any], *, path: str
) -> V3CapabilityFlags:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _V3_CAPABILITY_FLAG_KEYS, path=path)
    try:
        return V3CapabilityFlags(
            generational_population=_bool_field(
                data, "generational_population", path=path
            ),
            kinship_inheritance=_bool_field(data, "kinship_inheritance", path=path),
            multi_polity_migration=_bool_field(
                data, "multi_polity_migration", path=path
            ),
            institutional_economy=_bool_field(data, "institutional_economy", path=path),
            cultural_historical_memory=_bool_field(
                data, "cultural_historical_memory", path=path
            ),
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_v4_capability_flags(flags: V4CapabilityFlags) -> dict[str, Any]:
    return {
        "organizations": flags.organizations,
        "formal_rules": flags.formal_rules,
        "legal_disputes": flags.legal_disputes,
        "diplomacy": flags.diplomacy,
        "organized_conflict": flags.organized_conflict,
        "infrastructure_networks": flags.infrastructure_networks,
        "supply_chains": flags.supply_chains,
        "markets_credit": flags.markets_credit,
        "science": flags.science,
        "epidemics": flags.epidemics,
        "ecological_feedback": flags.ecological_feedback,
        "disasters": flags.disasters,
    }


def _decode_v4_capability_flags(
    data: Mapping[str, Any], *, path: str
) -> V4CapabilityFlags:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _V4_CAPABILITY_FLAG_KEYS, path=path)
    try:
        return V4CapabilityFlags(
            organizations=_bool_field(data, "organizations", path=path),
            formal_rules=_bool_field(data, "formal_rules", path=path),
            legal_disputes=_bool_field(data, "legal_disputes", path=path),
            diplomacy=_bool_field(data, "diplomacy", path=path),
            organized_conflict=_bool_field(data, "organized_conflict", path=path),
            infrastructure_networks=_bool_field(
                data, "infrastructure_networks", path=path
            ),
            supply_chains=_bool_field(data, "supply_chains", path=path),
            markets_credit=_bool_field(data, "markets_credit", path=path),
            science=_bool_field(data, "science", path=path),
            epidemics=_bool_field(data, "epidemics", path=path),
            ecological_feedback=_bool_field(data, "ecological_feedback", path=path),
            disasters=_bool_field(data, "disasters", path=path),
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_kinship(spec: KinshipSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_kinship(data: Mapping[str, Any], *, path: str) -> KinshipSpec:
    from agents.models import AgentId
    from simulation.runner_models import (
        KinshipAdmitLinkPolicy,
        KinshipBootstrapEdgeSpec,
    )

    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    forbidden = set(data) & _KINSHIP_FORBIDDEN_KEYS
    if forbidden:
        raise RunnerSerializationError("unknown_field", path)
    _require_keys(data, _KINSHIP_KEYS, path=path)
    edges_raw = data["bootstrap_edges"]
    if not isinstance(edges_raw, list):
        raise RunnerSerializationError("invalid_array", f"{path}.bootstrap_edges")
    edges: list[KinshipBootstrapEdgeSpec] = []
    for index, item in enumerate(edges_raw):
        item_path = f"{path}.bootstrap_edges[{index}]"
        if not isinstance(item, dict):
            raise RunnerSerializationError("invalid_object", item_path)
        _require_keys(item, _KINSHIP_BOOTSTRAP_EDGE_KEYS, path=item_path)
        try:
            edges.append(
                KinshipBootstrapEdgeSpec(
                    parent_agent_id=AgentId(
                        _str_field(item, "parent_agent_id", path=item_path)
                    ),
                    child_agent_id=AgentId(
                        _str_field(item, "child_agent_id", path=item_path)
                    ),
                    established_tick=_nonneg_int_field(
                        item, "established_tick", path=item_path
                    ),
                )
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", item_path) from exc
    policy_raw = data["admit_link_policy"]
    if not isinstance(policy_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.admit_link_policy")
    _require_keys(
        policy_raw, _KINSHIP_ADMIT_LINK_KEYS, path=f"{path}.admit_link_policy"
    )
    try:
        return KinshipSpec(
            bootstrap_edges=tuple(edges),
            max_query_depth=_nonneg_int_field(data, "max_query_depth", path=path),
            max_parents_per_child=_nonneg_int_field(
                data, "max_parents_per_child", path=path
            ),
            perception_mode=_str_field(data, "perception_mode", path=path),
            admit_link_policy=KinshipAdmitLinkPolicy(
                allow_parent_links_on_admit=_bool_field(
                    policy_raw,
                    "allow_parent_links_on_admit",
                    path=f"{path}.admit_link_policy",
                ),
                require_living_parent=_bool_field(
                    policy_raw,
                    "require_living_parent",
                    path=f"{path}.admit_link_policy",
                ),
            ),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_dependency_care(spec: DependencyCareSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_dependency_care(
    data: Mapping[str, Any], *, path: str
) -> DependencyCareSpec:
    from simulation.runner_models import (
        CareActionPolicySpec,
        DependencyCareNeedPolicySpec,
    )

    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    forbidden = set(data) & _DEPENDENCY_CARE_FORBIDDEN_KEYS
    if forbidden:
        raise RunnerSerializationError("unknown_field", path)
    _require_keys(data, _DEPENDENCY_CARE_KEYS, path=path)
    needs_raw = data["enabled_needs"]
    if not isinstance(needs_raw, list) or not needs_raw:
        raise RunnerSerializationError("invalid_array", f"{path}.enabled_needs")
    enabled_list: list[str] = []
    for index, item in enumerate(needs_raw):
        item_path = f"{path}.enabled_needs[{index}]"
        if type(item) is not str:
            raise RunnerSerializationError("invalid_string", item_path)
        enabled_list.append(item)
    policies_raw = data["need_policies"]
    if not isinstance(policies_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.need_policies")
    policies: dict[str, DependencyCareNeedPolicySpec] = {}
    for need_id, policy_raw in policies_raw.items():
        policy_path = f"{path}.need_policies.{need_id}"
        if type(need_id) is not str:
            raise RunnerSerializationError("invalid_string", policy_path)
        if not isinstance(policy_raw, dict):
            raise RunnerSerializationError("invalid_object", policy_path)
        forbidden_policy = set(policy_raw) & _DEPENDENCY_CARE_FORBIDDEN_KEYS
        if forbidden_policy:
            raise RunnerSerializationError("unknown_field", policy_path)
        _require_keys(policy_raw, _DEPENDENCY_CARE_NEED_POLICY_KEYS, path=policy_path)
        try:
            policies[need_id] = DependencyCareNeedPolicySpec(
                self_satisfy=_bool_field(policy_raw, "self_satisfy", path=policy_path),
                unmet_accrual_per_tick=_required_float(
                    policy_raw, "unmet_accrual_per_tick", path=policy_path
                ),
                critical_threshold=_required_float(
                    policy_raw, "critical_threshold", path=policy_path
                ),
                critical_consequence=_str_field(
                    policy_raw, "critical_consequence", path=policy_path
                ),
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", policy_path) from exc
    action_raw = data["care_action_policy"]
    if not isinstance(action_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.care_action_policy")
    _require_keys(
        action_raw,
        _DEPENDENCY_CARE_ACTION_POLICY_KEYS,
        path=f"{path}.care_action_policy",
    )
    try:
        return DependencyCareSpec(
            enabled_needs=tuple(enabled_list),
            need_policies=policies,
            care_action_policy=CareActionPolicySpec(
                allow_feed=_bool_field(
                    action_raw, "allow_feed", path=f"{path}.care_action_policy"
                ),
                allow_transport=_bool_field(
                    action_raw, "allow_transport", path=f"{path}.care_action_policy"
                ),
                allow_help_safety=_bool_field(
                    action_raw, "allow_help_safety", path=f"{path}.care_action_policy"
                ),
                allow_teach_learning=_bool_field(
                    action_raw,
                    "allow_teach_learning",
                    path=f"{path}.care_action_policy",
                ),
                require_colocated=_bool_field(
                    action_raw, "require_colocated", path=f"{path}.care_action_policy"
                ),
            ),
            perception_mode=_str_field(data, "perception_mode", path=path),
            caregiving_cognition_mode=_str_field(
                data, "caregiving_cognition_mode", path=path
            ),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_developmental_learning(spec: DevelopmentalLearningSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_developmental_learning(
    data: Mapping[str, Any], *, path: str
) -> DevelopmentalLearningSpec:
    from agents.cognition.developmental_learning import (
        DevelopmentalDomainRate,
        DevelopmentalStageCompose,
    )

    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _DEVELOPMENTAL_LEARNING_KEYS, path=path)
    domains_raw = data["enabled_domains"]
    if not isinstance(domains_raw, list) or not domains_raw:
        raise RunnerSerializationError("invalid_array", f"{path}.enabled_domains")
    enabled_domains: list[str] = []
    for index, item in enumerate(domains_raw):
        item_path = f"{path}.enabled_domains[{index}]"
        if type(item) is not str:
            raise RunnerSerializationError("invalid_string", item_path)
        enabled_domains.append(item)
    sources_raw = data["enabled_sources"]
    if not isinstance(sources_raw, list) or not sources_raw:
        raise RunnerSerializationError("invalid_array", f"{path}.enabled_sources")
    enabled_sources: list[str] = []
    for index, item in enumerate(sources_raw):
        item_path = f"{path}.enabled_sources[{index}]"
        if type(item) is not str:
            raise RunnerSerializationError("invalid_string", item_path)
        enabled_sources.append(item)
    rates_raw = data["domain_rates"]
    if not isinstance(rates_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.domain_rates")
    domain_rates: dict[str, DevelopmentalDomainRate] = {}
    for domain_id, rate_raw in rates_raw.items():
        rate_path = f"{path}.domain_rates.{domain_id}"
        if type(domain_id) is not str:
            raise RunnerSerializationError("invalid_string", rate_path)
        if not isinstance(rate_raw, dict):
            raise RunnerSerializationError("invalid_object", rate_path)
        _require_keys(rate_raw, _DEVELOPMENTAL_DOMAIN_RATE_KEYS, path=rate_path)
        try:
            compose = DevelopmentalStageCompose(
                _str_field(rate_raw, "stage_compose", path=rate_path)
            )
            domain_rates[domain_id] = DevelopmentalDomainRate(
                base_rate=_required_float(rate_raw, "base_rate", path=rate_path),
                stage_compose=compose,
                min_exposures=_nonneg_int_field(
                    rate_raw, "min_exposures", path=rate_path
                ),
                confidence_floor=_required_float(
                    rate_raw, "confidence_floor", path=rate_path
                ),
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", rate_path) from exc
    weights_raw = data["source_weights"]
    if not isinstance(weights_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.source_weights")
    source_weights: dict[str, float] = {}
    for source_id, _weight in weights_raw.items():
        weight_path = f"{path}.source_weights.{source_id}"
        if type(source_id) is not str:
            raise RunnerSerializationError("invalid_string", weight_path)
        try:
            source_weights[source_id] = _required_float(
                weights_raw, source_id, path=path + ".source_weights"
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", weight_path) from exc
    budget_raw = data["cognitive_budget_coupling"]
    if not isinstance(budget_raw, dict):
        raise RunnerSerializationError(
            "invalid_object", f"{path}.cognitive_budget_coupling"
        )
    _require_keys(
        budget_raw, _DEVELOPMENTAL_BUDGET_KEYS, path=f"{path}.cognitive_budget_coupling"
    )
    try:
        return DevelopmentalLearningSpec(
            enabled_domains=tuple(enabled_domains),
            enabled_sources=tuple(enabled_sources),
            domain_rates=domain_rates,
            source_weights=source_weights,
            applicability=_str_field(data, "applicability", path=path),
            cognitive_budget_coupling=DevelopmentalCognitiveBudgetCoupling(
                mode=_str_field(
                    budget_raw, "mode", path=f"{path}.cognitive_budget_coupling"
                ),
                acquisition_cost_units=_nonneg_int_field(
                    budget_raw,
                    "acquisition_cost_units",
                    path=f"{path}.cognitive_budget_coupling",
                ),
                degrade_policy=_str_field(
                    budget_raw,
                    "degrade_policy",
                    path=f"{path}.cognitive_budget_coupling",
                ),
            ),
            developmental_learning_mode=_str_field(
                data, "developmental_learning_mode", path=path
            ),
            learner_species_defaults_id=_str_field(
                data, "learner_species_defaults_id", path=path
            ),
            max_entries_per_domain=_nonneg_int_field(
                data, "max_entries_per_domain", path=path
            ),
            divergence_salt_policy=_str_field(
                data, "divergence_salt_policy", path=path
            ),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_mentorship(spec: MentorshipSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_mentorship(data: Mapping[str, Any], *, path: str) -> MentorshipSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _MENTORSHIP_KEYS, path=path)
    kinds_raw = data["enabled_content_kinds"]
    if not isinstance(kinds_raw, list) or not kinds_raw:
        raise RunnerSerializationError("invalid_array", f"{path}.enabled_content_kinds")
    enabled_kinds: list[str] = []
    for index, item in enumerate(kinds_raw):
        item_path = f"{path}.enabled_content_kinds[{index}]"
        if type(item) is not str:
            raise RunnerSerializationError("invalid_string", item_path)
        enabled_kinds.append(item)
    bond_raw = data["bond_policy"]
    if not isinstance(bond_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.bond_policy")
    _require_keys(bond_raw, _MENTORSHIP_BOND_POLICY_KEYS, path=f"{path}.bond_policy")
    lineage_raw = data["lineage_policy"]
    if not isinstance(lineage_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.lineage_policy")
    _require_keys(
        lineage_raw, _MENTORSHIP_LINEAGE_POLICY_KEYS, path=f"{path}.lineage_policy"
    )
    bias_raw = data["partner_bias"]
    if not isinstance(bias_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.partner_bias")
    _require_keys(bias_raw, _MENTORSHIP_PARTNER_BIAS_KEYS, path=f"{path}.partner_bias")
    try:
        return MentorshipSpec(
            enabled_content_kinds=tuple(enabled_kinds),
            bond_policy=MentorshipBondPolicy(
                form_after_successful_acts=_nonneg_int_field(
                    bond_raw, "form_after_successful_acts", path=f"{path}.bond_policy"
                ),
                min_trust=_required_float(
                    bond_raw, "min_trust", path=f"{path}.bond_policy"
                ),
                reinforce_on_learning_evidence=_bool_field(
                    bond_raw,
                    "reinforce_on_learning_evidence",
                    path=f"{path}.bond_policy",
                ),
                decay_per_tick=_required_float(
                    bond_raw, "decay_per_tick", path=f"{path}.bond_policy"
                ),
                offer_window_extend=_nonneg_int_field(
                    bond_raw, "offer_window_extend", path=f"{path}.bond_policy"
                ),
                symmetric=_bool_field(
                    bond_raw, "symmetric", path=f"{path}.bond_policy"
                ),
            ),
            lineage_policy=MentorshipLineagePolicy(
                max_hop_depth=_nonneg_int_field(
                    lineage_raw, "max_hop_depth", path=f"{path}.lineage_policy"
                ),
                record_attempts=_bool_field(
                    lineage_raw, "record_attempts", path=f"{path}.lineage_policy"
                ),
                allow_learner_mutation=_bool_field(
                    lineage_raw,
                    "allow_learner_mutation",
                    path=f"{path}.lineage_policy",
                ),
                mutation_requires_evidence=_bool_field(
                    lineage_raw,
                    "mutation_requires_evidence",
                    path=f"{path}.lineage_policy",
                ),
                confidence_inherit_mode=_str_field(
                    lineage_raw,
                    "confidence_inherit_mode",
                    path=f"{path}.lineage_policy",
                ),
            ),
            partner_bias=MentorshipPartnerBias(
                mode=_str_field(bias_raw, "mode", path=f"{path}.partner_bias"),
                communicate_weight=_required_float(
                    bias_raw, "communicate_weight", path=f"{path}.partner_bias"
                ),
                content_kind_affinity=_bool_field(
                    bias_raw, "content_kind_affinity", path=f"{path}.partner_bias"
                ),
            ),
            mentorship_mode=_str_field(data, "mentorship_mode", path=path),
            requires_teaching_interaction=_bool_field(
                data, "requires_teaching_interaction", path=path
            ),
            max_bonds_per_owner=_nonneg_int_field(
                data, "max_bonds_per_owner", path=path
            ),
            max_lineage_entries_per_owner=_nonneg_int_field(
                data, "max_lineage_entries_per_owner", path=path
            ),
            applicability=_str_field(data, "applicability", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_cultural_feature_provenance(
    spec: CulturalFeatureProvenanceSpec,
) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_cultural_feature_provenance(
    data: Mapping[str, Any], *, path: str
) -> CulturalFeatureProvenanceSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _CULTURAL_FEATURE_PROVENANCE_KEYS, path=path)
    kinds_raw = data["enabled_feature_kinds"]
    if not isinstance(kinds_raw, list) or not kinds_raw:
        raise RunnerSerializationError("invalid_array", f"{path}.enabled_feature_kinds")
    enabled_kinds: list[str] = []
    for index, item in enumerate(kinds_raw):
        item_path = f"{path}.enabled_feature_kinds[{index}]"
        if type(item) is not str:
            raise RunnerSerializationError("invalid_string", item_path)
        enabled_kinds.append(item)
    channels_raw = data["enabled_provenance_channels"]
    if not isinstance(channels_raw, list) or not channels_raw:
        raise RunnerSerializationError(
            "invalid_array", f"{path}.enabled_provenance_channels"
        )
    enabled_channels: list[str] = []
    for index, item in enumerate(channels_raw):
        item_path = f"{path}.enabled_provenance_channels[{index}]"
        if type(item) is not str:
            raise RunnerSerializationError("invalid_string", item_path)
        enabled_channels.append(item)
    mutation_raw = data["mutation_policy"]
    if not isinstance(mutation_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.mutation_policy")
    _require_keys(
        mutation_raw,
        _CULTURAL_FEATURE_MUTATION_POLICY_KEYS,
        path=f"{path}.mutation_policy",
    )
    recomb_raw = data["recombination_policy"]
    if not isinstance(recomb_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.recombination_policy")
    _require_keys(
        recomb_raw,
        _CULTURAL_FEATURE_RECOMBINATION_POLICY_KEYS,
        path=f"{path}.recombination_policy",
    )
    compose_raw = data["uptake_compose"]
    if not isinstance(compose_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.uptake_compose")
    _require_keys(
        compose_raw,
        _CULTURAL_FEATURE_UPTAKE_COMPOSE_KEYS,
        path=f"{path}.uptake_compose",
    )
    bias_raw = data["bias_policy"]
    if not isinstance(bias_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.bias_policy")
    _require_keys(
        bias_raw, _CULTURAL_FEATURE_BIAS_POLICY_KEYS, path=f"{path}.bias_policy"
    )
    try:
        return CulturalFeatureProvenanceSpec(
            enabled_feature_kinds=tuple(enabled_kinds),
            enabled_provenance_channels=tuple(enabled_channels),
            mutation_policy=CulturalFeatureMutationPolicy(
                allow_mutation=_bool_field(
                    mutation_raw, "allow_mutation", path=f"{path}.mutation_policy"
                ),
                mutation_requires_evidence=_bool_field(
                    mutation_raw,
                    "mutation_requires_evidence",
                    path=f"{path}.mutation_policy",
                ),
                max_token_edits=_nonneg_int_field(
                    mutation_raw, "max_token_edits", path=f"{path}.mutation_policy"
                ),
                rng_namespace=_str_field(
                    mutation_raw, "rng_namespace", path=f"{path}.mutation_policy"
                ),
            ),
            recombination_policy=CulturalFeatureRecombinationPolicy(
                allow_recombination=_bool_field(
                    recomb_raw,
                    "allow_recombination",
                    path=f"{path}.recombination_policy",
                ),
                max_parents=_nonneg_int_field(
                    recomb_raw, "max_parents", path=f"{path}.recombination_policy"
                ),
                min_token_overlap=_required_float(
                    recomb_raw,
                    "min_token_overlap",
                    path=f"{path}.recombination_policy",
                ),
            ),
            uptake_compose=CulturalFeatureUptakeCompose(
                naming=_bool_field(
                    compose_raw, "naming", path=f"{path}.uptake_compose"
                ),
                narrative=_bool_field(
                    compose_raw, "narrative", path=f"{path}.uptake_compose"
                ),
                norms=_bool_field(compose_raw, "norms", path=f"{path}.uptake_compose"),
                conventions=_bool_field(
                    compose_raw, "conventions", path=f"{path}.uptake_compose"
                ),
                teaching=_bool_field(
                    compose_raw, "teaching", path=f"{path}.uptake_compose"
                ),
                artifacts=_bool_field(
                    compose_raw, "artifacts", path=f"{path}.uptake_compose"
                ),
                mentorship=_bool_field(
                    compose_raw, "mentorship", path=f"{path}.uptake_compose"
                ),
                repositories=_bool_field(
                    compose_raw, "repositories", path=f"{path}.uptake_compose"
                ),
            ),
            bias_policy=CulturalFeatureBiasPolicy(
                mode=_str_field(bias_raw, "mode", path=f"{path}.bias_policy"),
                communicate_weight=_required_float(
                    bias_raw, "communicate_weight", path=f"{path}.bias_policy"
                ),
                content_affinity=_bool_field(
                    bias_raw, "content_affinity", path=f"{path}.bias_policy"
                ),
            ),
            cultural_feature_mode=_str_field(data, "cultural_feature_mode", path=path),
            max_beliefs_per_owner=_nonneg_int_field(
                data, "max_beliefs_per_owner", path=path
            ),
            max_evidence_refs=_nonneg_int_field(data, "max_evidence_refs", path=path),
            applicability=_str_field(data, "applicability", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


_GENERATIONAL_NARRATIVES_KEYS: Final[set[str]] = {
    "generational_narratives_mode",
    "source_loss_policy",
    "theme_policy",
    "max_witnesses",
    "max_records",
    "max_transitions",
    "max_declared_chain",
}


def _encode_generational_narratives(
    spec: GenerationalNarrativesSpec,
) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_generational_narratives(
    data: Mapping[str, Any], *, path: str
) -> GenerationalNarrativesSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _GENERATIONAL_NARRATIVES_KEYS, path=path)
    try:
        return GenerationalNarrativesSpec(
            generational_narratives_mode=_str_field(
                data, "generational_narratives_mode", path=path
            ),
            source_loss_policy=_str_field(data, "source_loss_policy", path=path),
            theme_policy=_str_field(data, "theme_policy", path=path),
            max_witnesses=_nonneg_int_field(data, "max_witnesses", path=path),
            max_records=_nonneg_int_field(data, "max_records", path=path),
            max_transitions=_nonneg_int_field(data, "max_transitions", path=path),
            max_declared_chain=_nonneg_int_field(data, "max_declared_chain", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_historical_memory_layers(
    spec: HistoricalMemoryLayersSpec,
) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_historical_memory_layers(
    data: Mapping[str, Any], *, path: str
) -> HistoricalMemoryLayersSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    forbidden = set(data) & _HISTORICAL_MEMORY_FORBIDDEN_ALIASES
    assmann_keys = {key for key in data if key.startswith("assmann_")}
    if forbidden or assmann_keys:
        _LOG.error(
            "historical_memory_forbidden_alias path=%s "
            "reason_code=historical_memory_forbidden_alias",
            path,
        )
        raise RunnerSerializationError("historical_memory_forbidden_alias", path)
    _require_keys(data, _HISTORICAL_MEMORY_LAYERS_KEYS, path=path)
    try:
        return HistoricalMemoryLayersSpec(
            mode=_str_field(data, "mode", path=path),
            max_communicative_hops=_nonneg_int_field(
                data, "max_communicative_hops", path=path
            ),
            witness_definition=_str_field(data, "witness_definition", path=path),
            include_narrative_lineage=_bool_field(
                data, "include_narrative_lineage", path=path
            ),
            include_cultural_features=_bool_field(
                data, "include_cultural_features", path=path
            ),
            include_artifact_edges=_bool_field(
                data, "include_artifact_edges", path=path
            ),
            include_teaching_edges=_bool_field(
                data, "include_teaching_edges", path=path
            ),
            generation_distance_weight=_required_float(
                data, "generation_distance_weight", path=path
            ),
            query_event_selector=_str_field(data, "query_event_selector", path=path),
            transition_tick_resolution=_str_field(
                data, "transition_tick_resolution", path=path
            ),
            applicability=_str_field(data, "applicability", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_durable_records(spec: DurableRecordsSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_durable_records(
    data: Mapping[str, Any], *, path: str
) -> DurableRecordsSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    forbidden = set(data) & _DURABLE_RECORDS_FORBIDDEN_ALIASES
    if forbidden:
        _LOG.error(
            "durable_records_forbidden_alias path=%s "
            "reason_code=durable_records_forbidden_alias",
            path,
        )
        raise RunnerSerializationError("durable_records_forbidden_alias", path)
    _require_keys(data, _DURABLE_RECORDS_KEYS, path=path)
    fidelity_raw = data["copy_fidelity_policy"]
    integrity_raw = data["integrity_policy"]
    annotation_raw = data["annotation_policy"]
    lineage_raw = data["lineage_policy"]
    if not isinstance(fidelity_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.copy_fidelity_policy")
    if not isinstance(integrity_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.integrity_policy")
    if not isinstance(annotation_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.annotation_policy")
    if not isinstance(lineage_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.lineage_policy")
    _require_keys(
        fidelity_raw, _DURABLE_COPY_FIDELITY_KEYS, path=f"{path}.copy_fidelity_policy"
    )
    _require_keys(
        integrity_raw, _DURABLE_INTEGRITY_KEYS, path=f"{path}.integrity_policy"
    )
    _require_keys(
        annotation_raw, _DURABLE_ANNOTATION_KEYS, path=f"{path}.annotation_policy"
    )
    _require_keys(lineage_raw, _DURABLE_LINEAGE_KEYS, path=f"{path}.lineage_policy")
    genres_raw = data["enabled_genres"]
    if not isinstance(genres_raw, list):
        raise RunnerSerializationError("invalid_array", f"{path}.enabled_genres")
    try:
        return DurableRecordsSpec(
            durable_records_mode=_str_field(data, "durable_records_mode", path=path),
            enabled_genres=tuple(
                _str_field({"v": item}, "v", path=f"{path}.enabled_genres[{index}]")
                for index, item in enumerate(genres_raw)
            ),
            copy_fidelity_policy=DurableCopyFidelityPolicy(
                default_fidelity=_str_field(
                    fidelity_raw,
                    "default_fidelity",
                    path=f"{path}.copy_fidelity_policy",
                ),
                max_mark_edits=_nonneg_int_field(
                    fidelity_raw, "max_mark_edits", path=f"{path}.copy_fidelity_policy"
                ),
                max_relation_edits=_nonneg_int_field(
                    fidelity_raw,
                    "max_relation_edits",
                    path=f"{path}.copy_fidelity_policy",
                ),
                preserve_genre=_bool_field(
                    fidelity_raw, "preserve_genre", path=f"{path}.copy_fidelity_policy"
                ),
                copy_requires_hold_or_colocation=_bool_field(
                    fidelity_raw,
                    "copy_requires_hold_or_colocation",
                    path=f"{path}.copy_fidelity_policy",
                ),
            ),
            integrity_policy=DurableIntegrityPolicy(
                allow_damage=_bool_field(
                    integrity_raw, "allow_damage", path=f"{path}.integrity_policy"
                ),
                allow_partial_loss=_bool_field(
                    integrity_raw, "allow_partial_loss", path=f"{path}.integrity_policy"
                ),
                tombstone_on_destroy=_bool_field(
                    integrity_raw,
                    "tombstone_on_destroy",
                    path=f"{path}.integrity_policy",
                ),
                partial_loss_min_marks_remaining=_nonneg_int_field(
                    integrity_raw,
                    "partial_loss_min_marks_remaining",
                    path=f"{path}.integrity_policy",
                ),
            ),
            annotation_policy=DurableAnnotationPolicy(
                max_annotations_per_record=_nonneg_int_field(
                    annotation_raw,
                    "max_annotations_per_record",
                    path=f"{path}.annotation_policy",
                ),
                annotations_survive_author_death=_bool_field(
                    annotation_raw,
                    "annotations_survive_author_death",
                    path=f"{path}.annotation_policy",
                ),
            ),
            lineage_policy=DurableLineagePolicy(
                max_copy_generation=_nonneg_int_field(
                    lineage_raw, "max_copy_generation", path=f"{path}.lineage_policy"
                ),
                track_source_on_edit=_bool_field(
                    lineage_raw, "track_source_on_edit", path=f"{path}.lineage_policy"
                ),
                destroyed_parent_blocks_copy=_bool_field(
                    lineage_raw,
                    "destroyed_parent_blocks_copy",
                    path=f"{path}.lineage_policy",
                ),
            ),
            perception_mode=_str_field(data, "perception_mode", path=path),
            rng_namespace=_str_field(data, "rng_namespace", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_knowledge_repositories(spec: KnowledgeRepositoriesSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_knowledge_repositories(
    data: Mapping[str, Any], *, path: str
) -> KnowledgeRepositoriesSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    forbidden = set(data) & _KNOWLEDGE_REPOSITORIES_FORBIDDEN_ALIASES
    if forbidden:
        _LOG.error(
            "knowledge_repositories_forbidden_alias path=%s "
            "reason_code=knowledge_repositories_forbidden_alias",
            path,
        )
        raise RunnerSerializationError("knowledge_repositories_forbidden_alias", path)
    _require_keys(data, _KNOWLEDGE_REPOSITORIES_KEYS, path=path)
    access_raw = data["access_policy"]
    capacity_raw = data["capacity_policy"]
    maintenance_raw = data["maintenance_policy"]
    index_raw = data["index_policy"]
    if not isinstance(access_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.access_policy")
    if not isinstance(capacity_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.capacity_policy")
    if not isinstance(maintenance_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.maintenance_policy")
    if not isinstance(index_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.index_policy")
    _require_keys(
        access_raw, _KNOWLEDGE_REPOSITORIES_ACCESS_KEYS, path=f"{path}.access_policy"
    )
    _require_keys(
        capacity_raw,
        _KNOWLEDGE_REPOSITORIES_CAPACITY_KEYS,
        path=f"{path}.capacity_policy",
    )
    _require_keys(
        maintenance_raw,
        _KNOWLEDGE_REPOSITORIES_MAINTENANCE_KEYS,
        path=f"{path}.maintenance_policy",
    )
    _require_keys(
        index_raw, _KNOWLEDGE_REPOSITORIES_INDEX_KEYS, path=f"{path}.index_policy"
    )
    try:
        return KnowledgeRepositoriesSpec(
            knowledge_repositories_mode=_str_field(
                data, "knowledge_repositories_mode", path=path
            ),
            access_policy=KnowledgeRepositoryAccessPolicy(
                default_access_mode=_str_field(
                    access_raw, "default_access_mode", path=f"{path}.access_policy"
                ),
                deposit_requires_colocation=_bool_field(
                    access_raw,
                    "deposit_requires_colocation",
                    path=f"{path}.access_policy",
                ),
                retrieve_requires_colocation=_bool_field(
                    access_raw,
                    "retrieve_requires_colocation",
                    path=f"{path}.access_policy",
                ),
                founder_list_survives_death=_bool_field(
                    access_raw,
                    "founder_list_survives_death",
                    path=f"{path}.access_policy",
                ),
            ),
            capacity_policy=KnowledgeRepositoryCapacityPolicy(
                max_repositories=_nonneg_int_field(
                    capacity_raw, "max_repositories", path=f"{path}.capacity_policy"
                ),
                max_members_per_repository=_nonneg_int_field(
                    capacity_raw,
                    "max_members_per_repository",
                    path=f"{path}.capacity_policy",
                ),
                max_index_entries=_nonneg_int_field(
                    capacity_raw, "max_index_entries", path=f"{path}.capacity_policy"
                ),
            ),
            maintenance_policy=KnowledgeRepositoryMaintenancePolicy(
                neglect_ticks=_nonneg_int_field(
                    maintenance_raw,
                    "neglect_ticks",
                    path=f"{path}.maintenance_policy",
                ),
                allow_destruction=_bool_field(
                    maintenance_raw,
                    "allow_destruction",
                    path=f"{path}.maintenance_policy",
                ),
                inaccessible_blocks_access=_bool_field(
                    maintenance_raw,
                    "inaccessible_blocks_access",
                    path=f"{path}.maintenance_policy",
                ),
                neglect_corrupts_index=_bool_field(
                    maintenance_raw,
                    "neglect_corrupts_index",
                    path=f"{path}.maintenance_policy",
                ),
            ),
            index_policy=KnowledgeRepositoryIndexPolicy(
                index_optional=_bool_field(
                    index_raw, "index_optional", path=f"{path}.index_policy"
                ),
                max_entries_per_index_op=_nonneg_int_field(
                    index_raw,
                    "max_entries_per_index_op",
                    path=f"{path}.index_policy",
                ),
                allow_corrupt_entries=_bool_field(
                    index_raw, "allow_corrupt_entries", path=f"{path}.index_policy"
                ),
            ),
            perception_mode=_str_field(data, "perception_mode", path=path),
            rng_namespace=_str_field(data, "rng_namespace", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_population_lifecycle(
    spec: PopulationLifecycleSpec, *, schema_version: str
) -> dict[str, Any]:
    include_developmental = schema_version == RUNNER_SCHEMA_VERSION_V26
    return spec.canonical_payload(include_developmental=include_developmental)


def _encode_knowledge_genealogy(spec: KnowledgeGenealogySpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _encode_possession_succession(spec: PossessionSuccessionSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_possession_succession(
    data: Mapping[str, Any], *, path: str
) -> PossessionSuccessionSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    if "mode" in data:
        _LOG.error(
            "possession_succession_mode_invalid path=%s "
            "reason_code=possession_succession_mode_invalid",
            path,
        )
        raise RunnerSerializationError("possession_succession_mode_invalid", path)
    forbidden = set(data) & _POSSESSION_SUCCESSION_FORBIDDEN_ALIASES
    if forbidden:
        _LOG.error(
            "possession_succession_law_forbidden path=%s "
            "reason_code=possession_succession_law_forbidden",
            path,
        )
        raise RunnerSerializationError("possession_succession_law_forbidden", path)
    _require_keys(data, _POSSESSION_SUCCESSION_KEYS, path=path)
    try:
        spec = PossessionSuccessionSpec(
            policy_id=_str_field(data, "policy_id", path=path),
            custody_mechanism=_str_field(data, "custody_mechanism", path=path),
        )
    except ValueError as exc:
        code = "invalid_model"
        message = str(exc)
        marker = "(code="
        if marker in message and message.endswith(")"):
            code = message[message.rfind(marker) + len(marker) : -1]
        _LOG.error(
            "possession_succession_invalid path=%s reason_code=%s",
            path,
            code,
        )
        raise RunnerSerializationError(code, path) from exc
    _LOG.debug(
        "runner_config_decode_possession_succession schema_version=%s present=%s "
        "custody_mechanism=%s",
        RUNNER_SCHEMA_VERSION_V38,
        True,
        spec.custody_mechanism,
    )
    return spec


def _encode_structured_commitments(spec: StructuredCommitmentsSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_structured_commitments(
    data: Mapping[str, Any], *, path: str
) -> StructuredCommitmentsSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    if "mode" in data:
        _LOG.error(
            "structured_commitments_mode_invalid path=%s "
            "reason_code=structured_commitments_mode_invalid",
            path,
        )
        raise RunnerSerializationError("structured_commitments_mode_invalid", path)
    forbidden = set(data) & _STRUCTURED_COMMITMENTS_FORBIDDEN_ALIASES
    if forbidden:
        _LOG.error(
            "structured_commitments_enforcement_forbidden path=%s "
            "reason_code=structured_commitments_enforcement_forbidden",
            path,
        )
        raise RunnerSerializationError(
            "structured_commitments_enforcement_forbidden", path
        )
    _require_keys(data, _STRUCTURED_COMMITMENTS_KEYS, path=path)
    try:
        spec = StructuredCommitmentsSpec(
            policy_id=_str_field(data, "policy_id", path=path),
            horizon_ticks=_nonneg_int_field(data, "horizon_ticks", path=path),
            max_open_interpretations=_nonneg_int_field(
                data, "max_open_interpretations", path=path
            ),
        )
    except ValueError as exc:
        code = "invalid_model"
        message = str(exc)
        marker = "(code="
        if marker in message and message.endswith(")"):
            code = message[message.rfind(marker) + len(marker) : -1]
        _LOG.error(
            "structured_commitments_invalid path=%s reason_code=%s",
            path,
            code,
        )
        raise RunnerSerializationError(code, path) from exc
    _LOG.debug(
        "runner_config_decode_structured_commitments present=%s "
        "policy_id=%s horizon_ticks=%s",
        True,
        spec.policy_id,
        spec.horizon_ticks,
    )
    return spec


def _encode_subjective_valuation(spec: SubjectiveValuationSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_subjective_valuation(
    data: Mapping[str, Any], *, path: str
) -> SubjectiveValuationSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    if "mode" in data:
        _LOG.error(
            "subjective_valuation_mode_invalid path=%s "
            "reason_code=subjective_valuation_mode_invalid",
            path,
        )
        raise RunnerSerializationError("subjective_valuation_mode_invalid", path)
    forbidden = set(data) & _SUBJECTIVE_VALUATION_FORBIDDEN_ALIASES
    if forbidden:
        _LOG.error(
            "subjective_valuation_price_forbidden path=%s "
            "reason_code=subjective_valuation_price_forbidden",
            path,
        )
        raise RunnerSerializationError("subjective_valuation_price_forbidden", path)
    _require_keys(data, _SUBJECTIVE_VALUATION_KEYS, path=path)
    try:
        spec = SubjectiveValuationSpec(
            policy_id=_str_field(data, "policy_id", path=path),
            horizon_ticks=_nonneg_int_field(data, "horizon_ticks", path=path),
            max_bundle=_nonneg_int_field(data, "max_bundle", path=path),
        )
    except ValueError as exc:
        code = "invalid_model"
        message = str(exc)
        marker = "(code="
        if marker in message and message.endswith(")"):
            code = message[message.rfind(marker) + len(marker) : -1]
        _LOG.error(
            "subjective_valuation_invalid path=%s reason_code=%s",
            path,
            code,
        )
        raise RunnerSerializationError(code, path) from exc
    _LOG.debug(
        "runner_config_decode_subjective_valuation present=%s "
        "policy_id=%s horizon_ticks=%s max_bundle=%s",
        True,
        spec.policy_id,
        spec.horizon_ticks,
        spec.max_bundle,
    )
    return spec


def _encode_resource_exchange_profile(
    spec: ResourceExchangeProfileSpec,
) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_resource_exchange_profile(
    data: Mapping[str, Any], *, path: str
) -> ResourceExchangeProfileSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    if "mode" in data:
        _LOG.info(
            "resource_exchange_profile_mode_invalid path=%s "
            "reason_code=resource_exchange_profile_mode_invalid",
            path,
        )
        _LOG.error(
            "resource_exchange_profile_mode_invalid path=%s "
            "reason_code=resource_exchange_profile_mode_invalid",
            path,
        )
        raise RunnerSerializationError("resource_exchange_profile_mode_invalid", path)
    forbidden = set(data) & _RESOURCE_EXCHANGE_PROFILE_FORBIDDEN_ALIASES
    if forbidden:
        _LOG.info(
            "resource_exchange_profile_money_forbidden path=%s "
            "reason_code=resource_exchange_profile_money_forbidden",
            path,
        )
        _LOG.error(
            "resource_exchange_profile_money_forbidden path=%s "
            "reason_code=resource_exchange_profile_money_forbidden",
            path,
        )
        raise RunnerSerializationError(
            "resource_exchange_profile_money_forbidden", path
        )
    _require_keys(data, _RESOURCE_EXCHANGE_PROFILE_KEYS, path=path)
    try:
        spec = ResourceExchangeProfileSpec(
            policy_id=_str_field(data, "policy_id", path=path),
            acceptance_window_ticks=_nonneg_int_field(
                data, "acceptance_window_ticks", path=path
            ),
        )
    except ValueError as exc:
        code = "invalid_model"
        message = str(exc)
        marker = "(code="
        if marker in message and message.endswith(")"):
            code = message[message.rfind(marker) + len(marker) : -1]
        _LOG.info(
            "resource_exchange_profile_invalid path=%s reason_code=%s",
            path,
            code,
        )
        _LOG.error(
            "resource_exchange_profile_invalid path=%s reason_code=%s",
            path,
            code,
        )
        raise RunnerSerializationError(code, path) from exc
    _LOG.debug(
        "runner_config_decode_resource_exchange_profile present=%s "
        "policy_id=%s acceptance_window_ticks=%s",
        True,
        spec.policy_id,
        spec.acceptance_window_ticks,
    )
    return spec


def _encode_collective_projects(spec: CollectiveProjectsSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_collective_projects(
    data: Mapping[str, Any], *, path: str
) -> CollectiveProjectsSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    if "mode" in data:
        _LOG.info(
            "collective_projects_mode_invalid path=%s "
            "reason_code=collective_projects_mode_invalid",
            path,
        )
        _LOG.error(
            "collective_projects_mode_invalid path=%s "
            "reason_code=collective_projects_mode_invalid",
            path,
        )
        raise RunnerSerializationError("collective_projects_mode_invalid", path)
    forbidden = set(data) & _COLLECTIVE_PROJECTS_FORBIDDEN_ALIASES
    if forbidden or any(
        value in {"archive", "library"}
        for value in data.values()
        if isinstance(value, str)
    ):
        _LOG.info(
            "collective_projects_leader_forbidden path=%s "
            "reason_code=collective_projects_leader_forbidden",
            path,
        )
        _LOG.error(
            "collective_projects_leader_forbidden path=%s "
            "reason_code=collective_projects_leader_forbidden",
            path,
        )
        raise RunnerSerializationError("collective_projects_leader_forbidden", path)
    _require_keys(data, _COLLECTIVE_PROJECTS_KEYS, path=path)
    try:
        spec = CollectiveProjectsSpec(
            policy_id=_str_field(data, "policy_id", path=path),
            idle_ticks=_nonneg_int_field(data, "idle_ticks", path=path),
        )
    except ValueError as exc:
        code = "invalid_model"
        message = str(exc)
        marker = "(code="
        if marker in message and message.endswith(")"):
            code = message[message.rfind(marker) + len(marker) : -1]
        _LOG.info(
            "collective_projects_invalid path=%s reason_code=%s",
            path,
            code,
        )
        _LOG.error(
            "collective_projects_invalid path=%s reason_code=%s",
            path,
            code,
        )
        raise RunnerSerializationError(code, path) from exc
    _LOG.debug(
        "runner_config_decode_collective_projects present=%s "
        "policy_id=%s idle_ticks=%s",
        True,
        spec.policy_id,
        spec.idle_ticks,
    )
    return spec


def _encode_public_goods(spec: PublicGoodsSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _encode_regions_migration(spec: RegionsMigrationSpec) -> dict[str, Any]:
    return spec.canonical()


_CONTACT_KEYS: Final[set[str]] = {"mode"}


def _encode_cultural_contact(spec: CulturalContactSpec) -> dict[str, Any]:
    _LOG.debug("runner_config_encode_cultural_contact mode=%s", spec.mode.value)
    return spec.canonical()


def _decode_cultural_contact(
    data: Mapping[str, Any], *, path: str
) -> CulturalContactSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _CONTACT_KEYS, path=path)
    try:
        return CulturalContactSpec(
            mode=ContactMode(_str_field(data, "mode", path=path))
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_cultural_contact", path) from exc


def _decode_regions_migration(
    data: Mapping[str, Any], *, path: str
) -> RegionsMigrationSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _REGIONS_MIGRATION_KEYS, path=path)
    regions: list[RegionDefinition] = []
    for index, row in enumerate(_object_list(data["regions"], path=f"{path}.regions")):
        row_path = f"{path}.regions[{index}]"
        _require_keys(row, {"region_id", "label"}, path=row_path)
        regions.append(
            RegionDefinition(
                _str_field(row, "region_id", path=row_path),
                _str_field(row, "label", path=row_path),
            )
        )
    memberships: list[LocationRegion] = []
    for index, row in enumerate(
        _object_list(data["location_regions"], path=f"{path}.location_regions")
    ):
        row_path = f"{path}.location_regions[{index}]"
        _require_keys(row, {"location_id", "region_id"}, path=row_path)
        memberships.append(
            LocationRegion(
                EntityId(_str_field(row, "location_id", path=row_path)),
                _str_field(row, "region_id", path=row_path),
            )
        )
    routes: list[RouteSpec] = []
    for index, row in enumerate(_object_list(data["routes"], path=f"{path}.routes")):
        row_path = f"{path}.routes[{index}]"
        _require_keys(
            row,
            {"endpoint_a", "endpoint_b", "duration_ticks", "fatigue_cost"},
            path=row_path,
        )
        fatigue_cost = row["fatigue_cost"]
        if isinstance(fatigue_cost, bool) or not isinstance(fatigue_cost, (int, float)):
            raise RunnerSerializationError("invalid_number", f"{row_path}.fatigue_cost")
        routes.append(
            RouteSpec(
                EntityId(_str_field(row, "endpoint_a", path=row_path)),
                EntityId(_str_field(row, "endpoint_b", path=row_path)),
                _positive_int_field(row, "duration_ticks", path=row_path),
                float(fatigue_cost),
            )
        )
    try:
        mode = CognitionMode(_str_field(data, "cognition_mode", path=path))
        return RegionsMigrationSpec(
            regions=regions,
            location_regions=memberships,
            routes=routes,
            max_arrival_wait_ticks=_nonneg_int_field(
                data, "max_arrival_wait_ticks", path=path
            ),
            residence_min_ticks=_positive_int_field(
                data, "residence_min_ticks", path=path
            ),
            destination_memory_limit=_positive_int_field(
                data, "destination_memory_limit", path=path
            ),
            destination_hop_limit=_positive_int_field(
                data, "destination_hop_limit", path=path
            ),
            cognition_mode=mode,
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_regions_migration", path) from exc


def _decode_public_goods(data: Mapping[str, Any], *, path: str) -> PublicGoodsSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    if "mode" in data:
        _LOG.info(
            "public_goods_mode_invalid path=%s reason_code=public_goods_mode_invalid",
            path,
        )
        _LOG.error(
            "public_goods_mode_invalid path=%s reason_code=public_goods_mode_invalid",
            path,
        )
        raise RunnerSerializationError("public_goods_mode_invalid", path)
    forbidden = set(data) & _PUBLIC_GOODS_FORBIDDEN_ALIASES
    if forbidden or any(
        value in {"archive", "library"}
        for value in data.values()
        if isinstance(value, str)
    ):
        _LOG.info(
            "public_goods_role_forbidden path=%s "
            "reason_code=public_goods_role_forbidden",
            path,
        )
        _LOG.error(
            "public_goods_role_forbidden path=%s "
            "reason_code=public_goods_role_forbidden",
            path,
        )
        raise RunnerSerializationError("public_goods_role_forbidden", path)
    _require_keys(data, _PUBLIC_GOODS_KEYS, path=path)
    try:
        spec = PublicGoodsSpec(
            policy_id=_str_field(data, "policy_id", path=path),
            decay_millis=_nonneg_int_field(data, "decay_millis", path=path),
        )
    except ValueError as exc:
        code = "invalid_model"
        message = str(exc)
        marker = "(code="
        if marker in message and message.endswith(")"):
            code = message[message.rfind(marker) + len(marker) : -1]
        _LOG.info("public_goods_invalid path=%s reason_code=%s", path, code)
        _LOG.error("public_goods_invalid path=%s reason_code=%s", path, code)
        raise RunnerSerializationError(code, path) from exc
    _LOG.debug(
        "runner_config_decode_public_goods present=%s policy_id=%s decay_millis=%s",
        True,
        spec.policy_id,
        spec.decay_millis,
    )
    return spec


def _encode_technique_lifecycle(spec: TechniqueLifecycleSpec) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_technique_lifecycle(
    data: Mapping[str, Any], *, path: str
) -> TechniqueLifecycleSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    if "mode" in data:
        _LOG.error(
            "technique_lifecycle_mode_invalid path=%s "
            "reason_code=technique_lifecycle_mode_invalid",
            path,
        )
        raise RunnerSerializationError("technique_lifecycle_mode_invalid", path)
    forbidden = set(data) & _TECHNIQUE_LIFECYCLE_FORBIDDEN_ALIASES
    if forbidden:
        _LOG.error(
            "technique_lifecycle_forbidden_alias path=%s "
            "reason_code=technique_lifecycle_forbidden_alias",
            path,
        )
        raise RunnerSerializationError("technique_lifecycle_forbidden_alias", path)
    _require_keys(data, _TECHNIQUE_LIFECYCLE_KEYS, path=path)
    anchors_raw = data["material_anchors"]
    if not isinstance(anchors_raw, list):
        raise RunnerSerializationError("invalid_array", f"{path}.material_anchors")
    anchors: list[TechniqueMaterialAnchor] = []
    for index, item in enumerate(anchors_raw):
        item_path = f"{path}.material_anchors[{index}]"
        if not isinstance(item, dict):
            raise RunnerSerializationError("invalid_object", item_path)
        if "requires_technique" in item or (
            set(item) & _TECHNIQUE_LIFECYCLE_FORBIDDEN_ALIASES
        ):
            _LOG.error(
                "technique_anchor_prerequisite_forbidden path=%s "
                "reason_code=technique_anchor_prerequisite_forbidden",
                item_path,
            )
            raise RunnerSerializationError(
                "technique_anchor_prerequisite_forbidden", item_path
            )
        _require_keys(item, _TECHNIQUE_MATERIAL_ANCHOR_KEYS, path=item_path)
        try:
            anchors.append(
                TechniqueMaterialAnchor(
                    content_key=_str_field(item, "content_key", path=item_path),
                    recipe_id=_str_field(item, "recipe_id", path=item_path),
                )
            )
        except ValueError as exc:
            code = "technique_anchor_content_key"
            message = str(exc)
            marker = "(code="
            if marker in message and message.endswith(")"):
                code = message[message.rfind(marker) + len(marker) : -1]
            raise RunnerSerializationError(code, item_path) from exc
    try:
        spec = TechniqueLifecycleSpec(
            policy_id=_str_field(data, "policy_id", path=path),
            diffusion_window_ticks=_nonneg_int_field(
                data, "diffusion_window_ticks", path=path
            ),
            rare_max=_nonneg_int_field(data, "rare_max", path=path),
            rediscovery_latch_ticks=_nonneg_int_field(
                data, "rediscovery_latch_ticks", path=path
            ),
            material_anchors=tuple(anchors),
        )
    except ValueError as exc:
        code = "invalid_model"
        message = str(exc)
        marker = "(code="
        if marker in message and message.endswith(")"):
            code = message[message.rfind(marker) + len(marker) : -1]
        _LOG.error(
            "technique_lifecycle_invalid path=%s reason_code=%s",
            path,
            code,
        )
        raise RunnerSerializationError(code, path) from exc
    _LOG.debug(
        "runner_config_decode_technique_lifecycle schema_version=%s present=%s "
        "anchor_count=%s diffusion_window_ticks=%s rare_max=%s "
        "rediscovery_latch_ticks=%s",
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        True,
        len(spec.material_anchors),
        spec.diffusion_window_ticks,
        spec.rare_max,
        spec.rediscovery_latch_ticks,
    )
    return spec


def _encode_bounded_experimentation(
    spec: BoundedExperimentationSpec,
) -> dict[str, Any]:
    return spec.canonical_payload()


def _decode_bounded_experimentation(
    data: Mapping[str, Any], *, path: str
) -> BoundedExperimentationSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    if "mode" in data:
        _LOG.error(
            "bounded_experimentation_mode_invalid path=%s "
            "reason_code=bounded_experimentation_mode_invalid",
            path,
        )
        raise RunnerSerializationError("bounded_experimentation_mode_invalid", path)
    forbidden = set(data) & _BOUNDED_EXPERIMENTATION_FORBIDDEN_ALIASES
    if forbidden:
        _LOG.error(
            "bounded_experimentation_forbidden_alias path=%s "
            "reason_code=bounded_experimentation_forbidden_alias",
            path,
        )
        raise RunnerSerializationError("bounded_experimentation_forbidden_alias", path)
    _require_keys(data, _BOUNDED_EXPERIMENTATION_KEYS, path=path)
    laws_raw = data["laws"]
    if not isinstance(laws_raw, list) or not laws_raw:
        raise RunnerSerializationError("invalid_array", f"{path}.laws")
    laws: list[ExperimentLaw] = []
    for index, item in enumerate(laws_raw):
        item_path = f"{path}.laws[{index}]"
        if not isinstance(item, dict):
            raise RunnerSerializationError("invalid_object", item_path)
        _require_keys(item, _EXPERIMENT_LAW_KEYS, path=item_path)
        try:
            laws.append(
                ExperimentLaw(
                    operator=_str_field(item, "operator", path=item_path),
                    operand_a_kind=_str_field(item, "operand_a_kind", path=item_path),
                    operand_b_kind=_str_field(item, "operand_b_kind", path=item_path),
                    process_token=_str_field(item, "process_token", path=item_path),
                    outcome_class=_str_field(item, "outcome_class", path=item_path),
                    delta=_str_field(item, "delta", path=item_path),
                    product_id=_str_field(item, "product_id", path=item_path),
                    harm_band=_str_field(item, "harm_band", path=item_path),
                    public_technique_token=_str_field(
                        item, "public_technique_token", path=item_path
                    ),
                )
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", item_path) from exc
    try:
        spec = BoundedExperimentationSpec(
            policy_id=_str_field(data, "policy_id", path=path),
            max_hypotheses=_nonneg_int_field(data, "max_hypotheses", path=path),
            max_trials_per_tick=_nonneg_int_field(
                data, "max_trials_per_tick", path=path
            ),
            repeat_threshold=_nonneg_int_field(data, "repeat_threshold", path=path),
            learn_into_genealogy=_bool_field(data, "learn_into_genealogy", path=path),
            allow_provider=_bool_field(data, "allow_provider", path=path),
            laws=tuple(laws),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc
    if spec.policy_id != BOUNDED_EXPERIMENTATION_POLICY_ID:
        raise RunnerSerializationError("invalid_model", path)
    _LOG.debug(
        "runner_config_decode_bounded_experimentation schema_path=%s "
        "present=%s law_count=%s",
        path,
        True,
        len(spec.laws),
    )
    return spec


def _decode_knowledge_genealogy(
    data: Mapping[str, Any], *, path: str
) -> KnowledgeGenealogySpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    forbidden = set(data) & _KNOWLEDGE_GENEALOGY_FORBIDDEN_ALIASES
    if forbidden:
        _LOG.error(
            "knowledge_genealogy_forbidden_alias path=%s "
            "reason_code=knowledge_genealogy_forbidden_alias",
            path,
        )
        raise RunnerSerializationError("knowledge_genealogy_forbidden_alias", path)
    _require_keys(data, _KNOWLEDGE_GENEALOGY_KEYS, path=path)
    lineage_raw = data["lineage_policy"]
    mutation_raw = data["mutation_policy"]
    compose_raw = data["uptake_compose"]
    query_raw = data["query_policy"]
    if not isinstance(lineage_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.lineage_policy")
    if not isinstance(mutation_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.mutation_policy")
    if not isinstance(compose_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.uptake_compose")
    if not isinstance(query_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.query_policy")
    _require_keys(
        lineage_raw,
        _KNOWLEDGE_GENEALOGY_LINEAGE_POLICY_KEYS,
        path=f"{path}.lineage_policy",
    )
    _require_keys(
        mutation_raw,
        _KNOWLEDGE_GENEALOGY_MUTATION_POLICY_KEYS,
        path=f"{path}.mutation_policy",
    )
    _require_keys(
        compose_raw,
        _KNOWLEDGE_GENEALOGY_UPTAKE_COMPOSE_KEYS,
        path=f"{path}.uptake_compose",
    )
    _require_keys(
        query_raw,
        _KNOWLEDGE_GENEALOGY_QUERY_POLICY_KEYS,
        path=f"{path}.query_policy",
    )
    kinds_raw = data["enabled_kinds"]
    if not isinstance(kinds_raw, list) or not kinds_raw:
        raise RunnerSerializationError("invalid_array", f"{path}.enabled_kinds")
    enabled_kinds: list[str] = []
    for index, item in enumerate(kinds_raw):
        item_path = f"{path}.enabled_kinds[{index}]"
        if type(item) is not str:
            raise RunnerSerializationError("invalid_string", item_path)
        enabled_kinds.append(item)
    try:
        return KnowledgeGenealogySpec(
            knowledge_genealogy_mode=_str_field(
                data, "knowledge_genealogy_mode", path=path
            ),
            enabled_kinds=tuple(enabled_kinds),
            lineage_policy=KnowledgeGenealogyLineagePolicy(
                max_entries_per_owner=_nonneg_int_field(
                    lineage_raw,
                    "max_entries_per_owner",
                    path=f"{path}.lineage_policy",
                ),
                max_parent_ids=_nonneg_int_field(
                    lineage_raw, "max_parent_ids", path=f"{path}.lineage_policy"
                ),
                max_hop_depth=_nonneg_int_field(
                    lineage_raw, "max_hop_depth", path=f"{path}.lineage_policy"
                ),
                allow_multi_parent=_bool_field(
                    lineage_raw,
                    "allow_multi_parent",
                    path=f"{path}.lineage_policy",
                ),
            ),
            mutation_policy=KnowledgeGenealogyMutationPolicy(
                allow_mutation=_bool_field(
                    mutation_raw, "allow_mutation", path=f"{path}.mutation_policy"
                ),
                allow_combination=_bool_field(
                    mutation_raw,
                    "allow_combination",
                    path=f"{path}.mutation_policy",
                ),
                mutation_distance_threshold=_required_float(
                    mutation_raw,
                    "mutation_distance_threshold",
                    path=f"{path}.mutation_policy",
                ),
                max_token_edits=_nonneg_int_field(
                    mutation_raw, "max_token_edits", path=f"{path}.mutation_policy"
                ),
                mutation_requires_evidence=_bool_field(
                    mutation_raw,
                    "mutation_requires_evidence",
                    path=f"{path}.mutation_policy",
                ),
                min_token_overlap=_required_float(
                    mutation_raw,
                    "min_token_overlap",
                    path=f"{path}.mutation_policy",
                ),
                require_combination_distinct_roots=_bool_field(
                    mutation_raw,
                    "require_combination_distinct_roots",
                    path=f"{path}.mutation_policy",
                ),
            ),
            uptake_compose=KnowledgeGenealogyUptakeCompose(
                teaching=_bool_field(
                    compose_raw, "teaching", path=f"{path}.uptake_compose"
                ),
                imitation=_bool_field(
                    compose_raw, "imitation", path=f"{path}.uptake_compose"
                ),
                written_record=_bool_field(
                    compose_raw, "written_record", path=f"{path}.uptake_compose"
                ),
                reconstruction=_bool_field(
                    compose_raw, "reconstruction", path=f"{path}.uptake_compose"
                ),
                developmental=_bool_field(
                    compose_raw, "developmental", path=f"{path}.uptake_compose"
                ),
                independent_discovery=_bool_field(
                    compose_raw,
                    "independent_discovery",
                    path=f"{path}.uptake_compose",
                ),
            ),
            query_policy=KnowledgeGenealogyQueryPolicy(
                max_query_depth=_nonneg_int_field(
                    query_raw, "max_query_depth", path=f"{path}.query_policy"
                ),
                include_dead_holders=_bool_field(
                    query_raw,
                    "include_dead_holders",
                    path=f"{path}.query_policy",
                ),
                independent_root_match=_str_field(
                    query_raw,
                    "independent_root_match",
                    path=f"{path}.query_policy",
                ),
            ),
            applicability=_str_field(data, "applicability", path=path),
            max_evidence_refs=_nonneg_int_field(data, "max_evidence_refs", path=path),
            rng_namespace=_str_field(data, "rng_namespace", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _decode_gradual_aging(data: Mapping[str, Any], *, path: str) -> object:
    from simulation.runner_models import GradualAgingSpec

    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _GRADUAL_AGING_KEYS, path=path)
    try:
        return GradualAgingSpec(
            intra_stage_interpolation=_bool_field(
                data, "intra_stage_interpolation", path=path
            )
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _decode_lifespan_distribution(data: Mapping[str, Any], *, path: str) -> object:
    from simulation.runner_models import LifespanDistributionSpec

    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _LIFESPAN_DISTRIBUTION_KEYS, path=path)
    params_raw = data["params"]
    if not isinstance(params_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.params")
    try:
        return LifespanDistributionSpec(
            distribution_id=_str_field(data, "distribution_id", path=path),
            params=dict(params_raw),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _decode_stage_capability_effects(raw: object, *, path: str) -> tuple[object, ...]:
    from world.lifecycle import LifecycleStageId
    from world.lifecycle_effects import StageCapabilityEffect

    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise RunnerSerializationError("invalid_array", path)
    effects: list[StageCapabilityEffect] = []
    for index, item in enumerate(raw):
        item_path = f"{path}[{index}]"
        if not isinstance(item, dict):
            raise RunnerSerializationError("invalid_object", item_path)
        forbidden = set(item) & {
            "authority",
            "leader",
            "social_rank",
            "respect",
            "role",
            "parent_id",
            "parent_ids",
            "child_id",
            "child_ids",
            "kinship",
            "heavy_labor",
            "long_travel",
            "teach",
            "combat_initiate",
        }
        if forbidden:
            raise RunnerSerializationError("unknown_field", item_path)
        _require_keys(item, _STAGE_CAPABILITY_EFFECT_KEYS, path=item_path)
        kinds_raw = item["denied_command_kinds"]
        if not isinstance(kinds_raw, list):
            raise RunnerSerializationError(
                "invalid_array", f"{item_path}.denied_command_kinds"
            )
        try:
            effects.append(
                StageCapabilityEffect(
                    stage_id=LifecycleStageId(
                        _str_field(item, "stage_id", path=item_path)
                    ),
                    physical_capacity_factor=_required_float(
                        item, "physical_capacity_factor", path=item_path
                    ),
                    learning_rate_factor=_required_float(
                        item, "learning_rate_factor", path=item_path
                    ),
                    fatigue_accrual_factor=_required_float(
                        item, "fatigue_accrual_factor", path=item_path
                    ),
                    denied_command_kinds=tuple(kinds_raw),
                )
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", item_path) from exc
    return tuple(effects)


def _decode_population_lifecycle(
    data: Mapping[str, Any], *, path: str, schema_version: str
) -> PopulationLifecycleSpec:
    from simulation.runner_models import (
        GradualAgingSpec,
        LifespanDistributionSpec,
        default_gradual_aging_spec,
        default_lifespan_distribution_spec,
    )
    from world.lifecycle import LifecycleStageId, LifecycleStageThreshold

    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    if schema_version == RUNNER_SCHEMA_VERSION_V26:
        _require_keys(data, _POPULATION_LIFECYCLE_KEYS_V26, path=path)
    else:
        _require_keys(data, _POPULATION_LIFECYCLE_KEYS, path=path)
    thresholds_raw = data["stage_thresholds"]
    if not isinstance(thresholds_raw, list):
        raise RunnerSerializationError("invalid_array", f"{path}.stage_thresholds")
    thresholds: list[LifecycleStageThreshold] = []
    for index, item in enumerate(thresholds_raw):
        item_path = f"{path}.stage_thresholds[{index}]"
        if not isinstance(item, dict):
            raise RunnerSerializationError("invalid_object", item_path)
        _require_keys(item, _STAGE_THRESHOLD_KEYS, path=item_path)
        try:
            thresholds.append(
                LifecycleStageThreshold(
                    LifecycleStageId(_str_field(item, "stage_id", path=item_path)),
                    _nonneg_int_field(item, "inclusive_max_age", path=item_path),
                )
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", item_path) from exc
    params_raw = data["demographic_policy_params"]
    if not isinstance(params_raw, dict):
        raise RunnerSerializationError(
            "invalid_object", f"{path}.demographic_policy_params"
        )
    if schema_version == RUNNER_SCHEMA_VERSION_V26:
        gradual_aging = _decode_gradual_aging(
            data["gradual_aging"], path=f"{path}.gradual_aging"
        )
        lifespan_distribution = _decode_lifespan_distribution(
            data["lifespan_distribution"], path=f"{path}.lifespan_distribution"
        )
        effects = _decode_stage_capability_effects(
            data["stage_capability_effects"],
            path=f"{path}.stage_capability_effects",
        )
        _LOG.debug(
            "population_lifecycle_developmental_decoded effect_count=%s "
            "distribution_id=%s interpolation=%s",
            len(effects),
            getattr(lifespan_distribution, "distribution_id", None),
            getattr(gradual_aging, "intra_stage_interpolation", None),
        )
    else:
        gradual_aging = default_gradual_aging_spec()
        lifespan_distribution = default_lifespan_distribution_spec()
        effects = ()
        _LOG.debug(
            "population_lifecycle_developmental_synthesized schema_version=%s",
            schema_version,
        )
    try:
        assert type(gradual_aging) is GradualAgingSpec
        assert type(lifespan_distribution) is LifespanDistributionSpec
        return PopulationLifecycleSpec(
            lifespan_ticks=_nonneg_int_field(data, "lifespan_ticks", path=path),
            stage_thresholds=tuple(thresholds),
            dependent_until_stage=LifecycleStageId(
                _str_field(data, "dependent_until_stage", path=path)
            ),
            demographic_policy_id=_str_field(data, "demographic_policy_id", path=path),
            demographic_policy_params=dict(params_raw),
            max_population=_nonneg_int_field(data, "max_population", path=path),
            natural_death_on_lifespan=_bool_field(
                data, "natural_death_on_lifespan", path=path
            ),
            stage_capability_effects=effects,  # type: ignore[arg-type]
            gradual_aging=gradual_aging,
            lifespan_distribution=lifespan_distribution,
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_new_agent_initialization(spec: object) -> dict[str, Any]:
    from simulation.new_agent_initialization import NewAgentInitializationSpec

    if type(spec) is not NewAgentInitializationSpec:
        raise TypeError("new_agent_initialization must be NewAgentInitializationSpec")
    return spec.canonical_payload()


def _decode_new_agent_initialization(
    data: Mapping[str, Any], *, path: str
) -> NewAgentInitializationSpec:
    from simulation.new_agent_initialization import (
        NEW_AGENT_INITIALIZATION_KEYS,
        CreationReasonCode,
        DependencyBindingPolicy,
        InnateDrivePolicy,
        NewAgentInitializationSpec,
        ObjectiveInheritancePolicy,
        ParameterDistributionSpec,
        PhysicalConditionPolicy,
        ProvenancePolicy,
        SpawnLocationPolicy,
    )

    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, set(NEW_AGENT_INITIALIZATION_KEYS), path=path)
    try:
        dist_raw = data["parameter_distributions"]
        if not isinstance(dist_raw, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.parameter_distributions"
            )
        _require_keys(
            dist_raw,
            {"distribution_id", "params"},
            path=f"{path}.parameter_distributions",
        )
        params_raw = dist_raw["params"]
        if not isinstance(params_raw, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.parameter_distributions.params"
            )
        innate_raw = data["innate_drive_policy"]
        if not isinstance(innate_raw, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.innate_drive_policy"
            )
        _require_keys(
            innate_raw, {"policy_id", "params"}, path=f"{path}.innate_drive_policy"
        )
        innate_params = innate_raw["params"]
        if not isinstance(innate_params, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.innate_drive_policy.params"
            )
        physical_raw = data["physical_condition_policy"]
        if not isinstance(physical_raw, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.physical_condition_policy"
            )
        _require_keys(
            physical_raw,
            {"policy_id", "params"},
            path=f"{path}.physical_condition_policy",
        )
        physical_params = physical_raw["params"]
        if not isinstance(physical_params, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.physical_condition_policy.params"
            )
        spawn_raw = data["spawn_location_policy"]
        if not isinstance(spawn_raw, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.spawn_location_policy"
            )
        _require_keys(
            spawn_raw, {"policy_id", "params"}, path=f"{path}.spawn_location_policy"
        )
        spawn_params = spawn_raw["params"]
        if not isinstance(spawn_params, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.spawn_location_policy.params"
            )
        dep_raw = data["dependency_binding"]
        if not isinstance(dep_raw, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.dependency_binding"
            )
        _require_keys(dep_raw, {"policy_id"}, path=f"{path}.dependency_binding")
        inherit_raw = data["objective_inheritance"]
        if not isinstance(inherit_raw, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.objective_inheritance"
            )
        _require_keys(
            inherit_raw, {"allowed_keys"}, path=f"{path}.objective_inheritance"
        )
        allowed_keys_raw = inherit_raw["allowed_keys"]
        if not isinstance(allowed_keys_raw, list):
            raise RunnerSerializationError(
                "invalid_array", f"{path}.objective_inheritance.allowed_keys"
            )
        reason_raw = data["creation_reason_policy"]
        if not isinstance(reason_raw, list):
            raise RunnerSerializationError(
                "invalid_array", f"{path}.creation_reason_policy"
            )
        for reason in reason_raw:
            if type(reason) is not str:
                raise RunnerSerializationError(
                    "invalid_string", f"{path}.creation_reason_policy"
                )
            CreationReasonCode(reason)
        prov_raw = data["provenance_policy"]
        if not isinstance(prov_raw, dict):
            raise RunnerSerializationError(
                "invalid_object", f"{path}.provenance_policy"
            )
        _require_keys(
            prov_raw,
            {"record_origin_refs", "allowed_roles"},
            path=f"{path}.provenance_policy",
        )
        roles_raw = prov_raw["allowed_roles"]
        if not isinstance(roles_raw, list):
            raise RunnerSerializationError(
                "invalid_array", f"{path}.provenance_policy.allowed_roles"
            )
        return NewAgentInitializationSpec(
            species_defaults_id=_str_field(data, "species_defaults_id", path=path),
            parameter_distributions=ParameterDistributionSpec(
                distribution_id=_str_field(
                    dist_raw, "distribution_id", path=f"{path}.parameter_distributions"
                ),
                params=dict(params_raw),
            ),
            innate_drive_policy=InnateDrivePolicy(
                policy_id=_str_field(
                    innate_raw, "policy_id", path=f"{path}.innate_drive_policy"
                ),
                params=dict(innate_params),
            ),
            physical_condition_policy=PhysicalConditionPolicy(
                policy_id=_str_field(
                    physical_raw,
                    "policy_id",
                    path=f"{path}.physical_condition_policy",
                ),
                params=dict(physical_params),
            ),
            spawn_location_policy=SpawnLocationPolicy(
                policy_id=_str_field(
                    spawn_raw, "policy_id", path=f"{path}.spawn_location_policy"
                ),
                params=dict(spawn_params),
            ),
            dependency_binding=DependencyBindingPolicy(
                policy_id=_str_field(
                    dep_raw, "policy_id", path=f"{path}.dependency_binding"
                )
            ),
            objective_inheritance=ObjectiveInheritancePolicy(
                allowed_keys=tuple(str(item) for item in allowed_keys_raw)
            ),
            creation_reason_policy=tuple(str(item) for item in reason_raw),
            provenance_policy=ProvenancePolicy(
                record_origin_refs=_bool_field(
                    prov_raw,
                    "record_origin_refs",
                    path=f"{path}.provenance_policy",
                ),
                allowed_roles=tuple(str(item) for item in roles_raw),
            ),
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_cognition_trace(spec: CognitionTraceSpec) -> dict[str, Any]:
    return {
        "enabled": spec.enabled,
        "detail": spec.detail.value,
        "sample_every_n_ticks": spec.sample_every_n_ticks,
        "max_bytes_per_invocation": spec.max_bytes_per_invocation,
    }


def _decode_cognition_trace(
    data: Mapping[str, Any], *, path: str
) -> CognitionTraceSpec:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, _COGNITION_TRACE_KEYS, path=path)
    detail_raw = _str_field(data, "detail", path=path)
    try:
        detail = CognitionTraceDetail(detail_raw)
    except ValueError as exc:
        raise RunnerSerializationError("invalid_enum", f"{path}.detail") from exc
    sample = data["sample_every_n_ticks"]
    if sample is not None and (
        isinstance(sample, bool) or not isinstance(sample, int) or sample < 1
    ):
        raise RunnerSerializationError("invalid_int", f"{path}.sample_every_n_ticks")
    max_bytes = data["max_bytes_per_invocation"]
    if max_bytes is not None and (
        isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 1
    ):
        raise RunnerSerializationError(
            "invalid_int", f"{path}.max_bytes_per_invocation"
        )
    try:
        return CognitionTraceSpec(
            enabled=_bool_field(data, "enabled", path=path),
            detail=detail,
            sample_every_n_ticks=sample,
            max_bytes_per_invocation=max_bytes,
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_runner_document(config: SimulationRunnerConfig) -> dict[str, Any]:
    document: dict[str, Any] = {
        "agents": [
            _encode_agent(agent, schema_version=config.schema_version)
            for agent in config.agents
        ],
        "cognition_failure_policy": config.cognition_failure_policy.value,
        "derivation_version": config.derivation_version,
        "mortality_mode": config.mortality_mode.value,
        "mortality_policy_version": config.mortality_policy_version,
        "persistence": {
            "checkpoint": {
                "cadence_ticks": config.persistence.checkpoint.cadence_ticks,
                "enabled": config.persistence.checkpoint.enabled,
            },
            "durable": config.persistence.durable,
        },
        "provider": _encode_provider(config.provider),
        "scenario": _encode_scenario(config.scenario),
        "schema_version": config.schema_version,
        "seed": config.seed,
        "stochastic_identity": config.stochastic_identity.value,
        "stop_policy": {
            "allow_cancellation": config.stop_policy.allow_cancellation,
            "allow_injected_stop": config.stop_policy.allow_injected_stop,
            "max_ticks": config.stop_policy.max_ticks,
            "stop_on_all_agents_terminal": (
                config.stop_policy.stop_on_all_agents_terminal
            ),
        },
    }
    if config.schema_version in {
        RUNNER_SCHEMA_VERSION_V3,
        RUNNER_SCHEMA_VERSION_V4,
        RUNNER_SCHEMA_VERSION_V5,
        RUNNER_SCHEMA_VERSION_V6,
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        document["capability_flags"] = _encode_capability_flags(config.capability_flags)
    if config.schema_version in {
        RUNNER_SCHEMA_VERSION_V4,
        RUNNER_SCHEMA_VERSION_V5,
        RUNNER_SCHEMA_VERSION_V6,
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        document["cognition_trace"] = _encode_cognition_trace(config.cognition_trace)
    if config.schema_version == RUNNER_SCHEMA_VERSION_V14 or (
        config.schema_version
        in {
            RUNNER_SCHEMA_VERSION_V15,
            RUNNER_SCHEMA_VERSION_V16,
            RUNNER_SCHEMA_VERSION_V17,
            RUNNER_SCHEMA_VERSION_V18,
            RUNNER_SCHEMA_VERSION_V19,
            RUNNER_SCHEMA_VERSION_V20,
            RUNNER_SCHEMA_VERSION_V21,
            RUNNER_SCHEMA_VERSION_V22,
            RUNNER_SCHEMA_VERSION_V23,
            RUNNER_SCHEMA_VERSION_V24,
            RUNNER_SCHEMA_VERSION_V25,
            RUNNER_SCHEMA_VERSION_V26,
            RUNNER_SCHEMA_VERSION_V27,
            RUNNER_SCHEMA_VERSION_V28,
            RUNNER_SCHEMA_VERSION_V29,
            RUNNER_SCHEMA_VERSION_V30,
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and config.environmental_dynamics is not None
    ):
        dynamics = config.environmental_dynamics
        if type(dynamics) is not EnvironmentalDynamicsSpec:
            raise TypeError(
                "environmental_dynamics must be EnvironmentalDynamicsSpec or None"
            )
        document["environmental_dynamics"] = dynamics.canonical_payload
    if config.schema_version in {
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        document["v3_capability_flags"] = _encode_v3_capability_flags(
            config.v3_capability_flags
        )
        _LOG.debug(
            "runner_config_encode_v3_flags schema_version=%s flag_count=%s",
            config.schema_version,
            len(config.v3_capability_flags.enabled_names()),
        )
    if config.schema_version in {
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
    } or (
        config.schema_version
        in {
            RUNNER_SCHEMA_VERSION_V27,
            RUNNER_SCHEMA_VERSION_V28,
            RUNNER_SCHEMA_VERSION_V29,
            RUNNER_SCHEMA_VERSION_V30,
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and config.v3_capability_flags.generational_population
    ):
        lifecycle = config.population_lifecycle
        if type(lifecycle) is not PopulationLifecycleSpec:
            raise TypeError(
                "population_lifecycle must be PopulationLifecycleSpec on "
                f"{config.schema_version}"
            )
        document["population_lifecycle"] = _encode_population_lifecycle(
            lifecycle,
            schema_version=(
                config.schema_version
                if config.schema_version
                not in {
                    RUNNER_SCHEMA_VERSION_V27,
                    RUNNER_SCHEMA_VERSION_V28,
                    RUNNER_SCHEMA_VERSION_V29,
                    RUNNER_SCHEMA_VERSION_V30,
                    RUNNER_SCHEMA_VERSION_V31,
                    RUNNER_SCHEMA_VERSION_V32,
                    RUNNER_SCHEMA_VERSION_V33,
                    RUNNER_SCHEMA_VERSION_V34,
                    RUNNER_SCHEMA_VERSION_V35,
                    RUNNER_SCHEMA_VERSION_V36,
                    RUNNER_SCHEMA_VERSION_V37,
                    RUNNER_SCHEMA_VERSION_V38,
                    RUNNER_SCHEMA_VERSION_V39,
                    RUNNER_SCHEMA_VERSION_V40,
                    RUNNER_SCHEMA_VERSION_V41,
                    RUNNER_SCHEMA_VERSION_V42,
                    RUNNER_SCHEMA_VERSION_V43,
                    RUNNER_SCHEMA_VERSION_V44,
                    RUNNER_SCHEMA_VERSION_V45,
                    RUNNER_SCHEMA_VERSION_V46,
                    RUNNER_SCHEMA_VERSION_V47,
                }
                else RUNNER_SCHEMA_VERSION_V26
            ),
        )
        _LOG.info(
            "runner_config_encode_population_lifecycle schema_version=%s "
            "generational_population=%s developmental_extensions=%s",
            config.schema_version,
            config.v3_capability_flags.generational_population,
            lifecycle.has_developmental_extensions(),
        )
        _LOG.debug(
            "runner_config_encode_population_lifecycle policy_id=%s effect_count=%s",
            lifecycle.demographic_policy_id,
            len(lifecycle.stage_capability_effects),
        )
    if config.schema_version in {
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
    } or (
        config.schema_version
        in {
            RUNNER_SCHEMA_VERSION_V27,
            RUNNER_SCHEMA_VERSION_V28,
            RUNNER_SCHEMA_VERSION_V29,
            RUNNER_SCHEMA_VERSION_V30,
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and config.v3_capability_flags.generational_population
    ):
        init_spec = config.new_agent_initialization
        document["new_agent_initialization"] = _encode_new_agent_initialization(
            init_spec
        )
        _LOG.debug(
            "runner_config_encode_new_agent_initialization schema_version=%s "
            "key_count=%s",
            config.schema_version,
            len(document["new_agent_initialization"]),
        )
    if config.schema_version in {
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        if config.v3_capability_flags.kinship_inheritance:
            if config.kinship is None:
                raise TypeError(
                    "kinship must be KinshipSpec when kinship_inheritance is on"
                )
            document["kinship"] = _encode_kinship(config.kinship)
            _LOG.info(
                "runner_config_encode_kinship schema_version=%s "
                "kinship_inheritance=%s generational_population=%s edge_count=%s "
                "perception_mode=%s",
                config.schema_version,
                config.v3_capability_flags.kinship_inheritance,
                config.v3_capability_flags.generational_population,
                len(config.kinship.bootstrap_edges),
                config.kinship.perception_mode,
            )
        document["v3_capability_flags"] = _encode_v3_capability_flags(
            config.v3_capability_flags
        )
        if config.v3_capability_flags.generational_population:
            lifecycle = config.population_lifecycle
            if type(lifecycle) is not PopulationLifecycleSpec:
                raise TypeError(
                    "population_lifecycle required on v27/v28 with "
                    "generational_population"
                )
            document["population_lifecycle"] = _encode_population_lifecycle(
                lifecycle, schema_version=RUNNER_SCHEMA_VERSION_V26
            )
    if config.schema_version in V4_RUNNER_SCHEMA_VERSIONS:
        document["v4_capability_flags"] = _encode_v4_capability_flags(
            config.v4_capability_flags
        )
        _LOG.debug(
            "runner_config_encode_v4_flags schema_version=%s flag_count=%s",
            config.schema_version,
            len(config.v4_capability_flags.enabled_names()),
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V57:
        if config.measurement_instruments is None:
            raise TypeError(
                "measurement_instruments required on runner-config-v57"
            )
        document["measurement_instruments"] = encode_measurement_instruments(
            config.measurement_instruments
        )
        _LOG.debug(
            "runner_config_encode_measurement schema_version=%s "
            "instrument_count=%s reference_count=%s",
            config.schema_version,
            len(config.measurement_instruments.instruments),
            len(config.measurement_instruments.references),
        )
    if config.schema_version in {
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
    }:
        if config.disease_mechanics is None:
            raise TypeError(
                "disease_mechanics required on runner-config-v58/v59"
            )
        document["disease_mechanics"] = encode_disease_mechanics(
            config.disease_mechanics
        )
        _LOG.debug(
            "runner_config_encode_disease schema_version=%s founder_count=%s",
            config.schema_version,
            len(config.disease_mechanics.initial_latent_entity_ids),
        )
        if config.measurement_instruments is not None:
            document["measurement_instruments"] = encode_measurement_instruments(
                config.measurement_instruments
            )
            _LOG.debug(
                "runner_config_encode_measurement schema_version=%s "
                "instrument_count=%s reference_count=%s",
                config.schema_version,
                len(config.measurement_instruments.instruments),
                len(config.measurement_instruments.references),
            )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V59:
        if config.medical_beliefs is None:
            raise TypeError("medical_beliefs required on runner-config-v59")
        document["medical_beliefs"] = encode_medical_beliefs(
            config.medical_beliefs
        )
        _LOG.debug(
            "runner_config_encode_medical_beliefs schema_version=%s policy_id=%s",
            config.schema_version,
            config.medical_beliefs.policy_id,
        )
    if config.schema_version in {
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        if config.ecological_resources is None:
            raise TypeError(
                "ecological_resources required on "
                "runner-config-v60/v61/v62/v63"
            )
        document["ecological_resources"] = encode_ecological_resources(
            config.ecological_resources
        )
        _LOG.debug(
            "runner_config_encode_ecological_resources schema_version=%s "
            "managed_count=%s",
            config.schema_version,
            len(config.ecological_resources.nodes),
        )
        if (
            config.schema_version
            in OVEREXPLOITATION_FAMILY_RUNNER_SCHEMA_VERSIONS
        ):
            if config.overexploitation is None:
                raise TypeError(
                    "overexploitation required on runner-config-v61/v62"
                )
            document["overexploitation"] = encode_overexploitation(
                config.overexploitation
            )
            _LOG.debug(
                "runner_config_encode_overexploitation schema_version=%s "
                "policy_id=%s",
                config.schema_version,
                config.overexploitation.policy_id,
            )
        elif (
            config.schema_version
            in OVEREXPLOITATION_ALLOWED_RUNNER_SCHEMA_VERSIONS
            and config.overexploitation is not None
        ):
            document["overexploitation"] = encode_overexploitation(
                config.overexploitation
            )
            _LOG.debug(
                "runner_config_encode_overexploitation schema_version=%s "
                "policy_id=%s",
                config.schema_version,
                config.overexploitation.policy_id,
            )
        if config.schema_version == RUNNER_SCHEMA_VERSION_V62:
            if config.commons_governance is None:
                raise TypeError(
                    "commons_governance required on runner-config-v62"
                )
            document["commons_governance"] = encode_commons_governance(
                config.commons_governance
            )
            _LOG.debug(
                "runner_config_encode_commons_governance schema_version=%s "
                "policy_id=%s stock_count=%s",
                config.schema_version,
                config.commons_governance.policy_id,
                len(config.commons_governance.stock_ids),
            )
        elif (
            config.schema_version
            in COMMONS_GOVERNANCE_ALLOWED_RUNNER_SCHEMA_VERSIONS
            and config.commons_governance is not None
        ):
            document["commons_governance"] = encode_commons_governance(
                config.commons_governance
            )
            _LOG.debug(
                "runner_config_encode_commons_governance schema_version=%s "
                "policy_id=%s stock_count=%s",
                config.schema_version,
                config.commons_governance.policy_id,
                len(config.commons_governance.stock_ids),
            )
        if config.schema_version == RUNNER_SCHEMA_VERSION_V63:
            if config.disasters is None:
                raise TypeError("disasters required on runner-config-v63")
            document["disasters"] = encode_disasters(config.disasters)
            _LOG.debug(
                "runner_config_encode_disasters schema_version=%s "
                "rule_count=%s schedule_count=%s",
                config.schema_version,
                len(config.disasters.rules),
                len(config.disasters.schedule),
            )
        if config.measurement_instruments is not None:
            document["measurement_instruments"] = encode_measurement_instruments(
                config.measurement_instruments
            )
            _LOG.debug(
                "runner_config_encode_measurement schema_version=%s "
                "instrument_count=%s reference_count=%s",
                config.schema_version,
                len(config.measurement_instruments.instruments),
                len(config.measurement_instruments.references),
            )
        if config.disease_mechanics is not None:
            document["disease_mechanics"] = encode_disease_mechanics(
                config.disease_mechanics
            )
            _LOG.debug(
                "runner_config_encode_disease schema_version=%s founder_count=%s",
                config.schema_version,
                len(config.disease_mechanics.initial_latent_entity_ids),
            )
        if config.medical_beliefs is not None:
            document["medical_beliefs"] = encode_medical_beliefs(
                config.medical_beliefs
            )
            _LOG.debug(
                "runner_config_encode_medical_beliefs schema_version=%s "
                "policy_id=%s",
                config.schema_version,
                config.medical_beliefs.policy_id,
            )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V28:
        if config.dependency_care is None:
            raise TypeError(
                "dependency_care must be DependencyCareSpec on runner-config-v28"
            )
        document["dependency_care"] = _encode_dependency_care(config.dependency_care)
        _LOG.info(
            "runner_config_encode_dependency_care schema_version=%s "
            "enabled_needs=%s caregiving_cognition_mode=%s perception_mode=%s",
            config.schema_version,
            list(config.dependency_care.enabled_needs),
            config.dependency_care.caregiving_cognition_mode,
            config.dependency_care.perception_mode,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V29:
        if config.developmental_learning is None:
            raise TypeError(
                "developmental_learning must be DevelopmentalLearningSpec on "
                "runner-config-v29"
            )
        document["developmental_learning"] = _encode_developmental_learning(
            config.developmental_learning
        )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
            _LOG.info(
                "runner_config_encode_dependency_care schema_version=%s "
                "enabled_needs=%s caregiving_cognition_mode=%s perception_mode=%s",
                config.schema_version,
                list(config.dependency_care.enabled_needs),
                config.dependency_care.caregiving_cognition_mode,
                config.dependency_care.perception_mode,
            )
        _LOG.info(
            "runner_config_encode_developmental_learning schema_version=%s "
            "enabled_domains=%s enabled_sources=%s "
            "developmental_learning_mode=%s applicability=%s "
            "learner_species_defaults_id=%s",
            config.schema_version,
            list(config.developmental_learning.enabled_domains),
            list(config.developmental_learning.enabled_sources),
            config.developmental_learning.developmental_learning_mode,
            config.developmental_learning.applicability,
            config.developmental_learning.learner_species_defaults_id,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V30:
        if config.mentorship is None:
            raise TypeError("mentorship must be MentorshipSpec on runner-config-v30")
        document["mentorship"] = _encode_mentorship(config.mentorship)
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
            _LOG.info(
                "runner_config_encode_developmental_learning schema_version=%s "
                "enabled_domains=%s enabled_sources=%s "
                "developmental_learning_mode=%s applicability=%s "
                "learner_species_defaults_id=%s",
                config.schema_version,
                list(config.developmental_learning.enabled_domains),
                list(config.developmental_learning.enabled_sources),
                config.developmental_learning.developmental_learning_mode,
                config.developmental_learning.applicability,
                config.developmental_learning.learner_species_defaults_id,
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
            _LOG.info(
                "runner_config_encode_dependency_care schema_version=%s "
                "enabled_needs=%s caregiving_cognition_mode=%s perception_mode=%s",
                config.schema_version,
                list(config.dependency_care.enabled_needs),
                config.dependency_care.caregiving_cognition_mode,
                config.dependency_care.perception_mode,
            )
        _LOG.info(
            "runner_config_encode_mentorship schema_version=%s "
            "content_kind_count=%s bond_policy_form_after=%s max_hop_depth=%s "
            "mentorship_mode=%s applicability=%s",
            config.schema_version,
            len(config.mentorship.enabled_content_kinds),
            config.mentorship.bond_policy.form_after_successful_acts,
            config.mentorship.lineage_policy.max_hop_depth,
            config.mentorship.mentorship_mode,
            config.mentorship.applicability,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V31:
        if config.cultural_feature_provenance is None:
            raise TypeError(
                "cultural_feature_provenance must be CulturalFeatureProvenanceSpec "
                "on runner-config-v31"
            )
        document["cultural_feature_provenance"] = _encode_cultural_feature_provenance(
            config.cultural_feature_provenance
        )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
            _LOG.info(
                "runner_config_encode_mentorship schema_version=%s "
                "content_kind_count=%s bond_policy_form_after=%s max_hop_depth=%s "
                "mentorship_mode=%s applicability=%s",
                config.schema_version,
                len(config.mentorship.enabled_content_kinds),
                config.mentorship.bond_policy.form_after_successful_acts,
                config.mentorship.lineage_policy.max_hop_depth,
                config.mentorship.mentorship_mode,
                config.mentorship.applicability,
            )
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
            _LOG.info(
                "runner_config_encode_developmental_learning schema_version=%s "
                "enabled_domains=%s enabled_sources=%s "
                "developmental_learning_mode=%s applicability=%s "
                "learner_species_defaults_id=%s",
                config.schema_version,
                list(config.developmental_learning.enabled_domains),
                list(config.developmental_learning.enabled_sources),
                config.developmental_learning.developmental_learning_mode,
                config.developmental_learning.applicability,
                config.developmental_learning.learner_species_defaults_id,
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
            _LOG.info(
                "runner_config_encode_dependency_care schema_version=%s "
                "enabled_needs=%s caregiving_cognition_mode=%s perception_mode=%s",
                config.schema_version,
                list(config.dependency_care.enabled_needs),
                config.dependency_care.caregiving_cognition_mode,
                config.dependency_care.perception_mode,
            )
        _LOG.info(
            "runner_config_encode_cultural_feature_provenance schema_version=%s "
            "feature_kind_count=%s channel_count=%s mutation_allowed=%s "
            "recombination_allowed=%s applicability=%s",
            config.schema_version,
            len(config.cultural_feature_provenance.enabled_feature_kinds),
            len(config.cultural_feature_provenance.enabled_provenance_channels),
            config.cultural_feature_provenance.mutation_policy.allow_mutation,
            config.cultural_feature_provenance.recombination_policy.allow_recombination,
            config.cultural_feature_provenance.applicability,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V32:
        if config.cultural_feature_provenance is None:
            raise TypeError(
                "cultural_feature_provenance must be CulturalFeatureProvenanceSpec "
                "on runner-config-v32"
            )
        if config.historical_memory_layers is None:
            raise TypeError(
                "historical_memory_layers must be HistoricalMemoryLayersSpec "
                "on runner-config-v32"
            )
        document["cultural_feature_provenance"] = _encode_cultural_feature_provenance(
            config.cultural_feature_provenance
        )
        document["historical_memory_layers"] = _encode_historical_memory_layers(
            config.historical_memory_layers
        )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
            _LOG.info(
                "runner_config_encode_mentorship schema_version=%s "
                "content_kind_count=%s bond_policy_form_after=%s max_hop_depth=%s "
                "mentorship_mode=%s applicability=%s",
                config.schema_version,
                len(config.mentorship.enabled_content_kinds),
                config.mentorship.bond_policy.form_after_successful_acts,
                config.mentorship.lineage_policy.max_hop_depth,
                config.mentorship.mentorship_mode,
                config.mentorship.applicability,
            )
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
            _LOG.info(
                "runner_config_encode_developmental_learning schema_version=%s "
                "enabled_domains=%s enabled_sources=%s "
                "developmental_learning_mode=%s applicability=%s "
                "learner_species_defaults_id=%s",
                config.schema_version,
                list(config.developmental_learning.enabled_domains),
                list(config.developmental_learning.enabled_sources),
                config.developmental_learning.developmental_learning_mode,
                config.developmental_learning.applicability,
                config.developmental_learning.learner_species_defaults_id,
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
            _LOG.info(
                "runner_config_encode_dependency_care schema_version=%s "
                "enabled_needs=%s caregiving_cognition_mode=%s perception_mode=%s",
                config.schema_version,
                list(config.dependency_care.enabled_needs),
                config.dependency_care.caregiving_cognition_mode,
                config.dependency_care.perception_mode,
            )
        _LOG.info(
            "runner_config_encode_cultural_feature_provenance schema_version=%s "
            "feature_kind_count=%s channel_count=%s mutation_allowed=%s "
            "recombination_allowed=%s applicability=%s",
            config.schema_version,
            len(config.cultural_feature_provenance.enabled_feature_kinds),
            len(config.cultural_feature_provenance.enabled_provenance_channels),
            config.cultural_feature_provenance.mutation_policy.allow_mutation,
            config.cultural_feature_provenance.recombination_policy.allow_recombination,
            config.cultural_feature_provenance.applicability,
        )
        _LOG.info(
            "runner_config_encode_historical_memory_layers schema_version=%s "
            "max_communicative_hops=%s witness_definition=%s "
            "query_event_selector=%s transition_tick_resolution=%s "
            "applicability=%s",
            config.schema_version,
            config.historical_memory_layers.max_communicative_hops,
            config.historical_memory_layers.witness_definition,
            config.historical_memory_layers.query_event_selector,
            config.historical_memory_layers.transition_tick_resolution,
            config.historical_memory_layers.applicability,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V33:
        if config.cultural_feature_provenance is None:
            raise TypeError(
                "cultural_feature_provenance must be CulturalFeatureProvenanceSpec "
                "on runner-config-v33"
            )
        if config.durable_records is None:
            raise TypeError(
                "durable_records must be DurableRecordsSpec on runner-config-v33"
            )
        document["cultural_feature_provenance"] = _encode_cultural_feature_provenance(
            config.cultural_feature_provenance
        )
        document["durable_records"] = _encode_durable_records(config.durable_records)
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
            _LOG.info(
                "runner_config_encode_mentorship schema_version=%s "
                "content_kind_count=%s bond_policy_form_after=%s max_hop_depth=%s "
                "mentorship_mode=%s applicability=%s",
                config.schema_version,
                len(config.mentorship.enabled_content_kinds),
                config.mentorship.bond_policy.form_after_successful_acts,
                config.mentorship.lineage_policy.max_hop_depth,
                config.mentorship.mentorship_mode,
                config.mentorship.applicability,
            )
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
            _LOG.info(
                "runner_config_encode_developmental_learning schema_version=%s "
                "enabled_domains=%s enabled_sources=%s "
                "developmental_learning_mode=%s applicability=%s "
                "learner_species_defaults_id=%s",
                config.schema_version,
                list(config.developmental_learning.enabled_domains),
                list(config.developmental_learning.enabled_sources),
                config.developmental_learning.developmental_learning_mode,
                config.developmental_learning.applicability,
                config.developmental_learning.learner_species_defaults_id,
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
            _LOG.info(
                "runner_config_encode_dependency_care schema_version=%s "
                "enabled_needs=%s caregiving_cognition_mode=%s perception_mode=%s",
                config.schema_version,
                list(config.dependency_care.enabled_needs),
                config.dependency_care.caregiving_cognition_mode,
                config.dependency_care.perception_mode,
            )
        _LOG.info(
            "runner_config_encode_cultural_feature_provenance schema_version=%s "
            "feature_kind_count=%s channel_count=%s mutation_allowed=%s "
            "recombination_allowed=%s applicability=%s",
            config.schema_version,
            len(config.cultural_feature_provenance.enabled_feature_kinds),
            len(config.cultural_feature_provenance.enabled_provenance_channels),
            config.cultural_feature_provenance.mutation_policy.allow_mutation,
            config.cultural_feature_provenance.recombination_policy.allow_recombination,
            config.cultural_feature_provenance.applicability,
        )
        _LOG.info(
            "runner_config_encode_durable_records schema_version=%s "
            "genre_count=%s default_fidelity=%s tombstone_on_destroy=%s "
            "perception_mode=%s layers_present=%s",
            config.schema_version,
            len(config.durable_records.enabled_genres),
            config.durable_records.copy_fidelity_policy.default_fidelity,
            config.durable_records.integrity_policy.tombstone_on_destroy,
            config.durable_records.perception_mode,
            config.historical_memory_layers is not None,
        )
        if config.historical_memory_layers is not None:
            _LOG.info(
                "runner_config_encode_historical_memory_layers schema_version=%s "
                "max_communicative_hops=%s witness_definition=%s "
                "query_event_selector=%s transition_tick_resolution=%s "
                "applicability=%s",
                config.schema_version,
                config.historical_memory_layers.max_communicative_hops,
                config.historical_memory_layers.witness_definition,
                config.historical_memory_layers.query_event_selector,
                config.historical_memory_layers.transition_tick_resolution,
                config.historical_memory_layers.applicability,
            )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V34:
        if config.cultural_feature_provenance is None:
            raise TypeError(
                "cultural_feature_provenance must be CulturalFeatureProvenanceSpec "
                "on runner-config-v34"
            )
        if config.durable_records is None:
            raise TypeError(
                "durable_records must be DurableRecordsSpec on runner-config-v34"
            )
        document["cultural_feature_provenance"] = _encode_cultural_feature_provenance(
            config.cultural_feature_provenance
        )
        document["durable_records"] = _encode_durable_records(config.durable_records)
        if config.knowledge_repositories is None:
            raise TypeError(
                "knowledge_repositories must be KnowledgeRepositoriesSpec "
                "on runner-config-v34"
            )
        document["knowledge_repositories"] = _encode_knowledge_repositories(
            config.knowledge_repositories
        )
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
            _LOG.info(
                "runner_config_encode_mentorship schema_version=%s "
                "content_kind_count=%s bond_policy_form_after=%s max_hop_depth=%s "
                "mentorship_mode=%s applicability=%s",
                config.schema_version,
                len(config.mentorship.enabled_content_kinds),
                config.mentorship.bond_policy.form_after_successful_acts,
                config.mentorship.lineage_policy.max_hop_depth,
                config.mentorship.mentorship_mode,
                config.mentorship.applicability,
            )
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
            _LOG.info(
                "runner_config_encode_developmental_learning schema_version=%s "
                "enabled_domains=%s enabled_sources=%s "
                "developmental_learning_mode=%s applicability=%s "
                "learner_species_defaults_id=%s",
                config.schema_version,
                list(config.developmental_learning.enabled_domains),
                list(config.developmental_learning.enabled_sources),
                config.developmental_learning.developmental_learning_mode,
                config.developmental_learning.applicability,
                config.developmental_learning.learner_species_defaults_id,
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
            _LOG.info(
                "runner_config_encode_dependency_care schema_version=%s "
                "enabled_needs=%s caregiving_cognition_mode=%s perception_mode=%s",
                config.schema_version,
                list(config.dependency_care.enabled_needs),
                config.dependency_care.caregiving_cognition_mode,
                config.dependency_care.perception_mode,
            )
        _LOG.info(
            "runner_config_encode_cultural_feature_provenance schema_version=%s "
            "feature_kind_count=%s channel_count=%s mutation_allowed=%s "
            "recombination_allowed=%s applicability=%s",
            config.schema_version,
            len(config.cultural_feature_provenance.enabled_feature_kinds),
            len(config.cultural_feature_provenance.enabled_provenance_channels),
            config.cultural_feature_provenance.mutation_policy.allow_mutation,
            config.cultural_feature_provenance.recombination_policy.allow_recombination,
            config.cultural_feature_provenance.applicability,
        )
        _LOG.info(
            "runner_config_encode_durable_records schema_version=%s "
            "genre_count=%s default_fidelity=%s tombstone_on_destroy=%s "
            "perception_mode=%s layers_present=%s",
            config.schema_version,
            len(config.durable_records.enabled_genres),
            config.durable_records.copy_fidelity_policy.default_fidelity,
            config.durable_records.integrity_policy.tombstone_on_destroy,
            config.durable_records.perception_mode,
            config.historical_memory_layers is not None,
        )
        _LOG.info(
            "runner_config_encode_knowledge_repositories schema_version=%s "
            "default_access_mode=%s max_repositories=%s neglect_ticks=%s "
            "perception_mode=%s",
            config.schema_version,
            config.knowledge_repositories.access_policy.default_access_mode,
            config.knowledge_repositories.capacity_policy.max_repositories,
            config.knowledge_repositories.maintenance_policy.neglect_ticks,
            config.knowledge_repositories.perception_mode,
        )
        if config.historical_memory_layers is not None:
            _LOG.info(
                "runner_config_encode_historical_memory_layers schema_version=%s "
                "max_communicative_hops=%s witness_definition=%s "
                "query_event_selector=%s transition_tick_resolution=%s "
                "applicability=%s",
                config.schema_version,
                config.historical_memory_layers.max_communicative_hops,
                config.historical_memory_layers.witness_definition,
                config.historical_memory_layers.query_event_selector,
                config.historical_memory_layers.transition_tick_resolution,
                config.historical_memory_layers.applicability,
            )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V35:
        if config.cultural_feature_provenance is None:
            raise TypeError(
                "cultural_feature_provenance must be CulturalFeatureProvenanceSpec "
                "on runner-config-v35"
            )
        if config.knowledge_genealogy is None:
            raise TypeError(
                "knowledge_genealogy must be KnowledgeGenealogySpec "
                "on runner-config-v35"
            )
        document["cultural_feature_provenance"] = _encode_cultural_feature_provenance(
            config.cultural_feature_provenance
        )
        document["knowledge_genealogy"] = _encode_knowledge_genealogy(
            config.knowledge_genealogy
        )
        if config.durable_records is not None:
            document["durable_records"] = _encode_durable_records(
                config.durable_records
            )
        if config.knowledge_repositories is not None:
            document["knowledge_repositories"] = _encode_knowledge_repositories(
                config.knowledge_repositories
            )
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
            _LOG.info(
                "runner_config_encode_mentorship schema_version=%s "
                "content_kind_count=%s bond_policy_form_after=%s max_hop_depth=%s "
                "mentorship_mode=%s applicability=%s",
                config.schema_version,
                len(config.mentorship.enabled_content_kinds),
                config.mentorship.bond_policy.form_after_successful_acts,
                config.mentorship.lineage_policy.max_hop_depth,
                config.mentorship.mentorship_mode,
                config.mentorship.applicability,
            )
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
            _LOG.info(
                "runner_config_encode_developmental_learning schema_version=%s "
                "enabled_domains=%s enabled_sources=%s "
                "developmental_learning_mode=%s applicability=%s "
                "learner_species_defaults_id=%s",
                config.schema_version,
                list(config.developmental_learning.enabled_domains),
                list(config.developmental_learning.enabled_sources),
                config.developmental_learning.developmental_learning_mode,
                config.developmental_learning.applicability,
                config.developmental_learning.learner_species_defaults_id,
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
            _LOG.info(
                "runner_config_encode_dependency_care schema_version=%s "
                "enabled_needs=%s caregiving_cognition_mode=%s perception_mode=%s",
                config.schema_version,
                list(config.dependency_care.enabled_needs),
                config.dependency_care.caregiving_cognition_mode,
                config.dependency_care.perception_mode,
            )
        _LOG.info(
            "runner_config_encode_cultural_feature_provenance schema_version=%s "
            "feature_kind_count=%s channel_count=%s mutation_allowed=%s "
            "recombination_allowed=%s applicability=%s",
            config.schema_version,
            len(config.cultural_feature_provenance.enabled_feature_kinds),
            len(config.cultural_feature_provenance.enabled_provenance_channels),
            config.cultural_feature_provenance.mutation_policy.allow_mutation,
            config.cultural_feature_provenance.recombination_policy.allow_recombination,
            config.cultural_feature_provenance.applicability,
        )
        _LOG.info(
            "runner_config_encode_knowledge_genealogy schema_version=%s "
            "kind_count=%s max_entries=%s max_hop_depth=%s "
            "allow_mutation=%s allow_combination=%s applicability=%s",
            config.schema_version,
            len(config.knowledge_genealogy.enabled_kinds),
            config.knowledge_genealogy.lineage_policy.max_entries_per_owner,
            config.knowledge_genealogy.lineage_policy.max_hop_depth,
            config.knowledge_genealogy.mutation_policy.allow_mutation,
            config.knowledge_genealogy.mutation_policy.allow_combination,
            config.knowledge_genealogy.applicability,
        )
        if config.durable_records is not None:
            _LOG.info(
                "runner_config_encode_durable_records schema_version=%s "
                "genre_count=%s default_fidelity=%s tombstone_on_destroy=%s "
                "perception_mode=%s layers_present=%s",
                config.schema_version,
                len(config.durable_records.enabled_genres),
                config.durable_records.copy_fidelity_policy.default_fidelity,
                config.durable_records.integrity_policy.tombstone_on_destroy,
                config.durable_records.perception_mode,
                config.historical_memory_layers is not None,
            )
        if config.knowledge_repositories is not None:
            _LOG.info(
                "runner_config_encode_knowledge_repositories schema_version=%s "
                "default_access_mode=%s max_repositories=%s neglect_ticks=%s "
                "perception_mode=%s",
                config.schema_version,
                config.knowledge_repositories.access_policy.default_access_mode,
                config.knowledge_repositories.capacity_policy.max_repositories,
                config.knowledge_repositories.maintenance_policy.neglect_ticks,
                config.knowledge_repositories.perception_mode,
            )
        if config.historical_memory_layers is not None:
            _LOG.info(
                "runner_config_encode_historical_memory_layers schema_version=%s "
                "max_communicative_hops=%s witness_definition=%s "
                "query_event_selector=%s transition_tick_resolution=%s "
                "applicability=%s",
                config.schema_version,
                config.historical_memory_layers.max_communicative_hops,
                config.historical_memory_layers.witness_definition,
                config.historical_memory_layers.query_event_selector,
                config.historical_memory_layers.transition_tick_resolution,
                config.historical_memory_layers.applicability,
            )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V36:
        if config.cultural_feature_provenance is None:
            raise TypeError(
                "cultural_feature_provenance must be CulturalFeatureProvenanceSpec "
                "on runner-config-v36"
            )
        if config.bounded_experimentation is None:
            raise TypeError(
                "bounded_experimentation must be BoundedExperimentationSpec "
                "on runner-config-v36"
            )
        document["cultural_feature_provenance"] = _encode_cultural_feature_provenance(
            config.cultural_feature_provenance
        )
        document["bounded_experimentation"] = _encode_bounded_experimentation(
            config.bounded_experimentation
        )
        if config.knowledge_genealogy is not None:
            document["knowledge_genealogy"] = _encode_knowledge_genealogy(
                config.knowledge_genealogy
            )
        if config.durable_records is not None:
            document["durable_records"] = _encode_durable_records(
                config.durable_records
            )
        if config.knowledge_repositories is not None:
            document["knowledge_repositories"] = _encode_knowledge_repositories(
                config.knowledge_repositories
            )
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
        _LOG.info(
            "runner_config_encode_bounded_experimentation schema_version=%s "
            "present=%s law_count=%s allow_provider=%s",
            config.schema_version,
            True,
            len(config.bounded_experimentation.laws),
            config.bounded_experimentation.allow_provider,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V37:
        if config.cultural_feature_provenance is None:
            raise TypeError(
                "cultural_feature_provenance must be CulturalFeatureProvenanceSpec "
                "on runner-config-v37"
            )
        if config.knowledge_genealogy is None:
            raise TypeError(
                "knowledge_genealogy must be KnowledgeGenealogySpec "
                "on runner-config-v37"
            )
        if config.technique_lifecycle is None:
            raise TypeError(
                "technique_lifecycle must be TechniqueLifecycleSpec "
                "on runner-config-v37"
            )
        document["cultural_feature_provenance"] = _encode_cultural_feature_provenance(
            config.cultural_feature_provenance
        )
        document["knowledge_genealogy"] = _encode_knowledge_genealogy(
            config.knowledge_genealogy
        )
        document["technique_lifecycle"] = _encode_technique_lifecycle(
            config.technique_lifecycle
        )
        if config.bounded_experimentation is not None:
            document["bounded_experimentation"] = _encode_bounded_experimentation(
                config.bounded_experimentation
            )
        if config.durable_records is not None:
            document["durable_records"] = _encode_durable_records(
                config.durable_records
            )
        if config.knowledge_repositories is not None:
            document["knowledge_repositories"] = _encode_knowledge_repositories(
                config.knowledge_repositories
            )
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
        _LOG.info(
            "runner_config_encode_technique_lifecycle schema_version=%s "
            "present=%s anchor_count=%s diffusion_window_ticks=%s rare_max=%s "
            "rediscovery_latch_ticks=%s",
            config.schema_version,
            True,
            len(config.technique_lifecycle.material_anchors),
            config.technique_lifecycle.diffusion_window_ticks,
            config.technique_lifecycle.rare_max,
            config.technique_lifecycle.rediscovery_latch_ticks,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V38:
        if config.possession_succession is None:
            raise TypeError(
                "possession_succession must be PossessionSuccessionSpec "
                "on runner-config-v38"
            )
        document["possession_succession"] = _encode_possession_succession(
            config.possession_succession
        )
        if config.cultural_feature_provenance is not None:
            document["cultural_feature_provenance"] = (
                _encode_cultural_feature_provenance(config.cultural_feature_provenance)
            )
        if config.knowledge_genealogy is not None:
            document["knowledge_genealogy"] = _encode_knowledge_genealogy(
                config.knowledge_genealogy
            )
        if config.technique_lifecycle is not None:
            document["technique_lifecycle"] = _encode_technique_lifecycle(
                config.technique_lifecycle
            )
        if config.bounded_experimentation is not None:
            document["bounded_experimentation"] = _encode_bounded_experimentation(
                config.bounded_experimentation
            )
        if config.durable_records is not None:
            document["durable_records"] = _encode_durable_records(
                config.durable_records
            )
        if config.knowledge_repositories is not None:
            document["knowledge_repositories"] = _encode_knowledge_repositories(
                config.knowledge_repositories
            )
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
        _LOG.info(
            "runner_config_encode_possession_succession schema_version=%s "
            "present=%s custody_mechanism=%s",
            config.schema_version,
            True,
            config.possession_succession.custody_mechanism,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V39:
        if config.structured_commitments is None:
            raise TypeError(
                "structured_commitments must be StructuredCommitmentsSpec "
                "on runner-config-v39"
            )
        document["structured_commitments"] = _encode_structured_commitments(
            config.structured_commitments
        )
        if config.possession_succession is not None:
            document["possession_succession"] = _encode_possession_succession(
                config.possession_succession
            )
        if config.cultural_feature_provenance is not None:
            document["cultural_feature_provenance"] = (
                _encode_cultural_feature_provenance(config.cultural_feature_provenance)
            )
        if config.knowledge_genealogy is not None:
            document["knowledge_genealogy"] = _encode_knowledge_genealogy(
                config.knowledge_genealogy
            )
        if config.technique_lifecycle is not None:
            document["technique_lifecycle"] = _encode_technique_lifecycle(
                config.technique_lifecycle
            )
        if config.bounded_experimentation is not None:
            document["bounded_experimentation"] = _encode_bounded_experimentation(
                config.bounded_experimentation
            )
        if config.durable_records is not None:
            document["durable_records"] = _encode_durable_records(
                config.durable_records
            )
        if config.knowledge_repositories is not None:
            document["knowledge_repositories"] = _encode_knowledge_repositories(
                config.knowledge_repositories
            )
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
        if config.kinship is not None:
            document["kinship"] = _encode_kinship(config.kinship)
        if config.population_lifecycle is not None:
            document["population_lifecycle"] = _encode_population_lifecycle(
                config.population_lifecycle, schema_version=config.schema_version
            )
        if config.new_agent_initialization is not None:
            document["new_agent_initialization"] = _encode_new_agent_initialization(
                config.new_agent_initialization
            )
        _LOG.info(
            "runner_config_encode_structured_commitments schema_version=%s "
            "present=%s horizon_ticks=%s max_open_interpretations=%s",
            config.schema_version,
            True,
            config.structured_commitments.horizon_ticks,
            config.structured_commitments.max_open_interpretations,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V40:
        if config.subjective_valuation is None:
            raise TypeError(
                "subjective_valuation must be SubjectiveValuationSpec "
                "on runner-config-v40"
            )
        document["subjective_valuation"] = _encode_subjective_valuation(
            config.subjective_valuation
        )
        if config.structured_commitments is not None:
            document["structured_commitments"] = _encode_structured_commitments(
                config.structured_commitments
            )
        if config.possession_succession is not None:
            document["possession_succession"] = _encode_possession_succession(
                config.possession_succession
            )
        if config.cultural_feature_provenance is not None:
            document["cultural_feature_provenance"] = (
                _encode_cultural_feature_provenance(config.cultural_feature_provenance)
            )
        if config.knowledge_genealogy is not None:
            document["knowledge_genealogy"] = _encode_knowledge_genealogy(
                config.knowledge_genealogy
            )
        if config.technique_lifecycle is not None:
            document["technique_lifecycle"] = _encode_technique_lifecycle(
                config.technique_lifecycle
            )
        if config.bounded_experimentation is not None:
            document["bounded_experimentation"] = _encode_bounded_experimentation(
                config.bounded_experimentation
            )
        if config.durable_records is not None:
            document["durable_records"] = _encode_durable_records(
                config.durable_records
            )
        if config.knowledge_repositories is not None:
            document["knowledge_repositories"] = _encode_knowledge_repositories(
                config.knowledge_repositories
            )
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
        if config.kinship is not None:
            document["kinship"] = _encode_kinship(config.kinship)
        if config.population_lifecycle is not None:
            document["population_lifecycle"] = _encode_population_lifecycle(
                config.population_lifecycle, schema_version=config.schema_version
            )
        if config.new_agent_initialization is not None:
            document["new_agent_initialization"] = _encode_new_agent_initialization(
                config.new_agent_initialization
            )
        _LOG.info(
            "runner_config_encode_subjective_valuation schema_version=%s "
            "present=%s horizon_ticks=%s max_bundle=%s",
            config.schema_version,
            True,
            config.subjective_valuation.horizon_ticks,
            config.subjective_valuation.max_bundle,
        )
    if config.schema_version == RUNNER_SCHEMA_VERSION_V41:
        if config.subjective_valuation is None:
            _LOG.error(
                "runner_config_encode_missing_object schema_version=%s "
                "object=subjective_valuation "
                "reason_code=resource_exchange_profile_requires_subjective_valuation",
                config.schema_version,
            )
            raise TypeError(
                "subjective_valuation must be SubjectiveValuationSpec "
                "on runner-config-v41"
            )
        if config.resource_exchange_profile is None:
            _LOG.error(
                "runner_config_encode_missing_object schema_version=%s "
                "object=resource_exchange_profile "
                "reason_code=v41_requires_resource_exchange_profile",
                config.schema_version,
            )
            raise TypeError(
                "resource_exchange_profile must be ResourceExchangeProfileSpec "
                "on runner-config-v41"
            )
        document["subjective_valuation"] = _encode_subjective_valuation(
            config.subjective_valuation
        )
        document["resource_exchange_profile"] = _encode_resource_exchange_profile(
            config.resource_exchange_profile
        )
        if config.structured_commitments is not None:
            document["structured_commitments"] = _encode_structured_commitments(
                config.structured_commitments
            )
        if config.possession_succession is not None:
            document["possession_succession"] = _encode_possession_succession(
                config.possession_succession
            )
        if config.cultural_feature_provenance is not None:
            document["cultural_feature_provenance"] = (
                _encode_cultural_feature_provenance(config.cultural_feature_provenance)
            )
        if config.knowledge_genealogy is not None:
            document["knowledge_genealogy"] = _encode_knowledge_genealogy(
                config.knowledge_genealogy
            )
        if config.technique_lifecycle is not None:
            document["technique_lifecycle"] = _encode_technique_lifecycle(
                config.technique_lifecycle
            )
        if config.bounded_experimentation is not None:
            document["bounded_experimentation"] = _encode_bounded_experimentation(
                config.bounded_experimentation
            )
        if config.durable_records is not None:
            document["durable_records"] = _encode_durable_records(
                config.durable_records
            )
        if config.knowledge_repositories is not None:
            document["knowledge_repositories"] = _encode_knowledge_repositories(
                config.knowledge_repositories
            )
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
        if config.kinship is not None:
            document["kinship"] = _encode_kinship(config.kinship)
        if config.population_lifecycle is not None:
            document["population_lifecycle"] = _encode_population_lifecycle(
                config.population_lifecycle, schema_version=config.schema_version
            )
        if config.new_agent_initialization is not None:
            document["new_agent_initialization"] = _encode_new_agent_initialization(
                config.new_agent_initialization
            )
        _LOG.info(
            "runner_config_encode_resource_exchange_profile schema_version=%s "
            "present=%s acceptance_window_ticks=%s",
            config.schema_version,
            True,
            config.resource_exchange_profile.acceptance_window_ticks,
        )
    if config.schema_version in {
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        if config.collective_projects is None and config.schema_version not in {
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            _LOG.error(
                "runner_config_encode_missing_object schema_version=%s "
                "object=collective_projects "
                "reason_code=v42_requires_collective_projects",
                config.schema_version,
            )
            raise TypeError(
                "collective_projects must be CollectiveProjectsSpec "
                "on runner-config-v42"
            )
        if config.collective_projects is not None:
            document["collective_projects"] = _encode_collective_projects(
                config.collective_projects
            )
        if config.schema_version in {
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            if (
                config.public_goods is None
                and config.schema_version == RUNNER_SCHEMA_VERSION_V43
            ):
                _LOG.error(
                    "runner_config_encode_missing_object schema_version=%s "
                    "object=public_goods reason_code=v43_requires_public_goods",
                    config.schema_version,
                )
                raise TypeError(
                    "public_goods must be PublicGoodsSpec on runner-config-v43"
                )
            if config.public_goods is not None:
                document["public_goods"] = _encode_public_goods(config.public_goods)
        if config.subjective_valuation is not None:
            document["subjective_valuation"] = _encode_subjective_valuation(
                config.subjective_valuation
            )
        if config.resource_exchange_profile is not None:
            document["resource_exchange_profile"] = _encode_resource_exchange_profile(
                config.resource_exchange_profile
            )
        if config.structured_commitments is not None:
            document["structured_commitments"] = _encode_structured_commitments(
                config.structured_commitments
            )
        if config.possession_succession is not None:
            document["possession_succession"] = _encode_possession_succession(
                config.possession_succession
            )
        if config.cultural_feature_provenance is not None:
            document["cultural_feature_provenance"] = (
                _encode_cultural_feature_provenance(config.cultural_feature_provenance)
            )
        if config.knowledge_genealogy is not None:
            document["knowledge_genealogy"] = _encode_knowledge_genealogy(
                config.knowledge_genealogy
            )
        if config.technique_lifecycle is not None:
            document["technique_lifecycle"] = _encode_technique_lifecycle(
                config.technique_lifecycle
            )
        if config.bounded_experimentation is not None:
            document["bounded_experimentation"] = _encode_bounded_experimentation(
                config.bounded_experimentation
            )
        if config.durable_records is not None:
            document["durable_records"] = _encode_durable_records(
                config.durable_records
            )
        if config.knowledge_repositories is not None:
            document["knowledge_repositories"] = _encode_knowledge_repositories(
                config.knowledge_repositories
            )
        if config.schema_version in {
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
        }:
            if config.regions_migration is None:
                raise TypeError("regions_migration required on runner-config-v44")
            document["regions_migration"] = _encode_regions_migration(
                config.regions_migration
            )
        elif (
            config.schema_version
            in {
                RUNNER_SCHEMA_VERSION_V46,
                RUNNER_SCHEMA_VERSION_V47,
                RUNNER_SCHEMA_VERSION_V48,
                RUNNER_SCHEMA_VERSION_V49,
                RUNNER_SCHEMA_VERSION_V50,
                RUNNER_SCHEMA_VERSION_V51,
                RUNNER_SCHEMA_VERSION_V52,
                RUNNER_SCHEMA_VERSION_V53,
                RUNNER_SCHEMA_VERSION_V54,
                RUNNER_SCHEMA_VERSION_V55,
                RUNNER_SCHEMA_VERSION_V56,
                RUNNER_SCHEMA_VERSION_V57,
                RUNNER_SCHEMA_VERSION_V58,
                RUNNER_SCHEMA_VERSION_V59,
                RUNNER_SCHEMA_VERSION_V60,
                RUNNER_SCHEMA_VERSION_V61,
                RUNNER_SCHEMA_VERSION_V62,
                RUNNER_SCHEMA_VERSION_V63,
            }
            and config.regions_migration is not None
        ):
            document["regions_migration"] = _encode_regions_migration(
                config.regions_migration
            )
        if config.schema_version == RUNNER_SCHEMA_VERSION_V45:
            if config.cultural_contact is None:
                raise TypeError("cultural_contact required on runner-config-v45")
            document["cultural_contact"] = _encode_cultural_contact(
                config.cultural_contact
            )
        elif config.schema_version in {
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            if config.cultural_contact is not None:
                document["cultural_contact"] = _encode_cultural_contact(
                    config.cultural_contact
                )
        if config.historical_memory_layers is not None:
            document["historical_memory_layers"] = _encode_historical_memory_layers(
                config.historical_memory_layers
            )
        if config.generational_narratives is not None:
            document["generational_narratives"] = _encode_generational_narratives(
                config.generational_narratives
            )
        if (
            config.schema_version == RUNNER_SCHEMA_VERSION_V55
            and config.generational_run is None
        ):
            raise TypeError("generational_run required on runner-config-v55")
        if (
            config.schema_version
            in {
                RUNNER_SCHEMA_VERSION_V55,
                RUNNER_SCHEMA_VERSION_V56,
                RUNNER_SCHEMA_VERSION_V57,
                RUNNER_SCHEMA_VERSION_V58,
                RUNNER_SCHEMA_VERSION_V59,
                RUNNER_SCHEMA_VERSION_V60,
                RUNNER_SCHEMA_VERSION_V61,
                RUNNER_SCHEMA_VERSION_V62,
                RUNNER_SCHEMA_VERSION_V63,
            }
            and config.generational_run is not None
        ):
            document["generational_run"] = encode_generational_run(
                config.generational_run
            )
            _LOG.info(
                "runner_config_encode_generational_run schema_version=%s "
                "max_generation_index=%s stop_on_extinction=%s "
                "criterion_count=%s criterion_cadence_ticks=%s "
                "historical_checkpoint_cadence_ticks=%s "
                "sample_on_generation_change=%s",
                config.schema_version,
                config.generational_run.max_generation_index,
                config.generational_run.stop_on_extinction,
                len(config.generational_run.experiment_criteria),
                config.generational_run.criterion_cadence_ticks,
                config.generational_run.historical_checkpoint_cadence_ticks,
                config.generational_run.sample_on_generation_change,
            )
        if config.mentorship is not None:
            document["mentorship"] = _encode_mentorship(config.mentorship)
        if config.developmental_learning is not None:
            document["developmental_learning"] = _encode_developmental_learning(
                config.developmental_learning
            )
        if config.dependency_care is not None:
            document["dependency_care"] = _encode_dependency_care(
                config.dependency_care
            )
        if config.kinship is not None:
            document["kinship"] = _encode_kinship(config.kinship)
        if config.population_lifecycle is not None:
            document["population_lifecycle"] = _encode_population_lifecycle(
                config.population_lifecycle, schema_version=config.schema_version
            )
        if config.new_agent_initialization is not None:
            document["new_agent_initialization"] = _encode_new_agent_initialization(
                config.new_agent_initialization
            )
            if config.collective_projects is not None:
                _LOG.info(
                    "runner_config_encode_collective_projects schema_version=%s "
                    "present=%s idle_ticks=%s",
                    config.schema_version,
                    True,
                    config.collective_projects.idle_ticks,
                )

    if config.experiment is not None:
        document["experiment"] = {
            "condition_id": config.experiment.condition_id,
            "experiment_id": config.experiment.experiment_id,
            "replicate_index": config.experiment.replicate_index,
            "seed_ordinal": config.experiment.seed_ordinal,
        }
    else:
        document["experiment"] = None
    return document


def _encode_lod_transition(transition: CognitiveLodTransition) -> dict[str, object]:
    return {"start_tick": transition.start_tick, "level": transition.level.value}


def _encode_cognitive_lod(spec: CognitiveLodSpec) -> dict[str, object]:
    return {
        "default_schedule": [
            _encode_lod_transition(transition)
            for transition in spec.default_schedule
        ],
        "founder_overrides": [
            {
                "agent_id": override.agent_id.value,
                "transitions": [
                    _encode_lod_transition(transition)
                    for transition in override.transitions
                ],
            }
            for override in spec.founder_overrides
        ],
    }


def _encode_event_driven(spec: EventDrivenCognitionSpec) -> dict[str, int]:
    return {
        "max_idle_ticks": spec.max_idle_ticks,
        "urgent_need_threshold": spec.urgent_need_threshold,
        "critical_health_threshold": spec.critical_health_threshold,
    }


def _encode_routine_policy(spec: RoutinePolicySpec) -> dict[str, str]:
    return {"policy_id": spec.policy_id}


def _encode_hierarchical_scheduler(
    spec: HierarchicalSchedulerSpec,
) -> dict[str, object]:
    return {
        "schema_version": spec.schema_version,
        "routine_interval_ticks": spec.routine_interval_ticks,
        "reflection_interval_ticks": spec.reflection_interval_ticks,
        "analytics_interval_ticks": spec.analytics_interval_ticks,
    }


def _decode_hierarchical_scheduler(data: object) -> HierarchicalSchedulerSpec:
    path = "$.hierarchical_scheduler"
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(
        data,
        {
            "schema_version",
            "routine_interval_ticks",
            "reflection_interval_ticks",
            "analytics_interval_ticks",
        },
        path=path,
    )
    schema_version = _str_field(data, "schema_version", path=path)
    try:
        return HierarchicalSchedulerSpec(
            schema_version=schema_version,
            routine_interval_ticks=_positive_int_field(
                data, "routine_interval_ticks", path=path
            ),
            reflection_interval_ticks=_positive_int_field(
                data, "reflection_interval_ticks", path=path
            ),
            analytics_interval_ticks=_positive_int_field(
                data, "analytics_interval_ticks", path=path
            ),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _encode_model_routing(spec: ModelRoutingSpec) -> dict[str, object]:
    return {
        "policy_version": spec.policy_version,
        "models": {
            task.value: model for task, model in spec.models
        },
    }


def _decode_model_routing(data: object) -> ModelRoutingSpec:
    path = "$.model_routing"
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, {"policy_version", "models"}, path=path)
    policy_version = _str_field(data, "policy_version", path=path)
    if policy_version != MODEL_ROUTING_POLICY_VERSION:
        raise RunnerSerializationError("invalid_model", f"{path}.policy_version")
    raw_models = data["models"]
    if not isinstance(raw_models, dict) or not raw_models:
        raise RunnerSerializationError("invalid_object", f"{path}.models")
    entries: list[tuple[CognitiveModelTask, str]] = []
    for raw_task, raw_model in raw_models.items():
        if not isinstance(raw_task, str):
            raise RunnerSerializationError("invalid_string", f"{path}.models")
        try:
            task = CognitiveModelTask(raw_task)
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_model", f"{path}.models.{raw_task}"
            ) from exc
        if not isinstance(raw_model, str):
            raise RunnerSerializationError(
                "invalid_string", f"{path}.models.{raw_task}"
            )
        entries.append((task, raw_model))
    try:
        return ModelRoutingSpec(models=tuple(entries))
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", f"{path}.models") from exc


def _decode_event_driven(data: object) -> EventDrivenCognitionSpec:
    path = "$.event_driven_cognition"
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, {key for key, _ in EVENT_DRIVEN_COGNITION_BOUNDS}, path=path)
    values = {}
    for key, maximum in EVENT_DRIVEN_COGNITION_BOUNDS:
        value = _nonneg_int_field(data, key, path=path)
        if not 1 <= value <= maximum:
            raise RunnerSerializationError("invalid_value", f"{path}.{key}")
        values[key] = value
    return EventDrivenCognitionSpec(**values)


def _decode_routine_policy(data: object) -> RoutinePolicySpec:
    path = "$.routine_policy"
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, {"policy_id"}, path=path)
    policy_id = _str_field(data, "policy_id", path=path)
    try:
        return RoutinePolicySpec(policy_id=policy_id)
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", f"{path}.policy_id") from exc


def encode_runner_config(config: SimulationRunnerConfig) -> bytes:
    """Encode a runner config to strict canonical UTF-8 JSON bytes."""
    if type(config) is not SimulationRunnerConfig:
        raise TypeError("encode_runner_config requires SimulationRunnerConfig")
    base_document = _encode_runner_document(config)
    if (
        config.cognitive_lod is None
        and config.event_driven_cognition is None
        and config.routine_policy is None
        and config.hierarchical_scheduler is None
        and config.model_routing is None
    ):
        return _canonical_dumps(base_document)
    envelope: dict[str, object] = {
        "schema_version": config.wire_schema_version,
        "base_config": base_document,
    }
    if config.cognitive_lod is not None:
        envelope["cognitive_lod"] = _encode_cognitive_lod(config.cognitive_lod)
    if config.event_driven_cognition is not None:
        envelope["event_driven_cognition"] = _encode_event_driven(
            config.event_driven_cognition
        )
    if config.routine_policy is not None:
        envelope["routine_policy"] = _encode_routine_policy(config.routine_policy)
    if config.hierarchical_scheduler is not None:
        if config.event_driven_cognition is None:
            raise RunnerSerializationError(
                "hierarchical_scheduler_requires_wake_policy",
                "$.event_driven_cognition",
            )
        envelope["hierarchical_scheduler"] = _encode_hierarchical_scheduler(
            config.hierarchical_scheduler
        )
    if config.model_routing is not None:
        envelope["model_routing"] = _encode_model_routing(config.model_routing)
    return _canonical_dumps(envelope)


def _decode_lod_transition(
    data: object, *, path: str
) -> CognitiveLodTransition:
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, {"start_tick", "level"}, path=path)
    start_tick = _nonneg_int_field(data, "start_tick", path=path)
    level_raw = _str_field(data, "level", path=path)
    try:
        level = CognitiveFidelityLevel(level_raw)
    except ValueError as exc:
        raise RunnerSerializationError("invalid_model", f"{path}.level") from exc
    return CognitiveLodTransition(start_tick=start_tick, level=level)


def _decode_lod_transition_list(
    data: object, *, path: str
) -> tuple[CognitiveLodTransition, ...]:
    if not isinstance(data, list):
        raise RunnerSerializationError("invalid_array", path)
    if len(data) > MAX_COGNITIVE_LOD_SCHEDULE_SEGMENTS:
        raise RunnerSerializationError("invalid_model", path)
    return tuple(
        _decode_lod_transition(item, path=f"{path}[{index}]")
        for index, item in enumerate(data)
    )


def _decode_cognitive_lod(data: object) -> CognitiveLodSpec:
    path = "$.cognitive_lod"
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(data, {"default_schedule", "founder_overrides"}, path=path)
    default_schedule = _decode_lod_transition_list(
        data["default_schedule"], path=f"{path}.default_schedule"
    )
    overrides_raw = data["founder_overrides"]
    if not isinstance(overrides_raw, list):
        raise RunnerSerializationError(
            "invalid_array", f"{path}.founder_overrides"
        )
    if len(overrides_raw) > MAX_COGNITIVE_LOD_OVERRIDES:
        raise RunnerSerializationError(
            "invalid_model", f"{path}.founder_overrides"
        )
    overrides: list[CognitiveLodOwnerSchedule] = []
    for index, item in enumerate(overrides_raw):
        item_path = f"{path}.founder_overrides[{index}]"
        if not isinstance(item, dict):
            raise RunnerSerializationError("invalid_object", item_path)
        _require_keys(item, {"agent_id", "transitions"}, path=item_path)
        agent_value = _str_field(item, "agent_id", path=item_path)
        try:
            agent_id = AgentId(agent_value)
        except ValueError as exc:
            raise RunnerSerializationError(
                "invalid_model", f"{item_path}.agent_id"
            ) from exc
        transitions = _decode_lod_transition_list(
            item["transitions"], path=f"{item_path}.transitions"
        )
        overrides.append(
            CognitiveLodOwnerSchedule(agent_id=agent_id, transitions=transitions)
        )
    if (
        len(default_schedule)
        + sum(len(override.transitions) for override in overrides)
        > MAX_COGNITIVE_LOD_TOTAL_TRANSITIONS
    ):
        raise RunnerSerializationError("invalid_model", path)
    try:
        return CognitiveLodSpec(
            default_schedule=default_schedule,
            founder_overrides=tuple(overrides),
        )
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", path) from exc


def _decode_environmental_dynamics(data: object) -> EnvironmentalDynamicsSpec:
    path = "$.environmental_dynamics"
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", path)
    _require_keys(
        data,
        {
            "hazard_rules",
            "season_length_ticks",
            "season_offsets",
            "shortage_windows",
            "yields",
        },
        path=path,
    )
    offsets_raw = data["season_offsets"]
    if not isinstance(offsets_raw, dict):
        raise RunnerSerializationError("invalid_object", f"{path}.season_offsets")
    offsets = {
        Season(name): _required_float(offsets_raw, name, path=f"{path}.season_offsets")
        for name in ("spring", "summer", "autumn", "winter")
    }
    yields = tuple(
        SeasonalYield(
            resource_kind=ResourceKind(item["resource_kind"]),
            season=Season(item["season"]),
            multiplier=item["multiplier"],
        )
        for item in _object_list(data["yields"], path=f"{path}.yields")
    )
    windows = tuple(
        ShortageWindow(
            resource_kind=ResourceKind(item["resource_kind"]),
            start_tick=item["start_tick"],
            duration_ticks=item["duration_ticks"],
        )
        for item in _object_list(
            data["shortage_windows"], path=f"{path}.shortage_windows"
        )
    )
    rules = tuple(
        HazardRule(
            kind=HazardKind(item["kind"]),
            season=Season(item["season"]),
            weather=WeatherCondition(item["weather"]),
            band=TemperatureBand(item["band"]),
            duration_ticks=item["duration_ticks"],
            exposure_extra=item["exposure_extra"],
        )
        for item in _object_list(data["hazard_rules"], path=f"{path}.hazard_rules")
    )
    return EnvironmentalDynamicsSpec(
        season_length_ticks=data["season_length_ticks"],
        season_offsets=offsets,
        yields=yields,
        shortage_windows=windows,
        hazard_rules=rules,
    )


def _object_list(value: object, *, path: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise RunnerSerializationError("invalid_array", path)
    rows: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise RunnerSerializationError("invalid_object", f"{path}[{index}]")
        rows.append(item)
    return rows


def decode_runner_config(payload: bytes) -> SimulationRunnerConfig:
    """Decode strict canonical runner config bytes."""
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("decode_runner_config requires bytes")
    try:
        decoder = json.JSONDecoder(object_pairs_hook=_reject_duplicate_keys)
        data = decoder.decode(bytes(payload).decode("utf-8"))
    except RunnerSerializationError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RunnerSerializationError("invalid_json", "$") from exc
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", "$")
    schema_version = data.get("schema_version")
    if not isinstance(schema_version, str):
        raise RunnerSerializationError("invalid_string", "$.schema_version")
    if schema_version not in SUPPORTED_RUNNER_WIRE_SCHEMA_VERSIONS:
        raise RunnerSerializationError("unsupported_version", "$.schema_version")
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V64,
        RUNNER_SCHEMA_VERSION_V65,
        RUNNER_SCHEMA_VERSION_V66,
        RUNNER_SCHEMA_VERSION_V67,
        RUNNER_SCHEMA_VERSION_V68,
    }:
        keys = {"schema_version", "base_config"}
        if schema_version == RUNNER_SCHEMA_VERSION_V68:
            keys.add("model_routing")
            for optional in (
                "cognitive_lod",
                "event_driven_cognition",
                "routine_policy",
                "hierarchical_scheduler",
            ):
                if optional in data:
                    keys.add(optional)
        elif schema_version == RUNNER_SCHEMA_VERSION_V67:
            keys.update(
                {
                    "event_driven_cognition",
                    "hierarchical_scheduler",
                }
            )
            if "cognitive_lod" in data:
                keys.add("cognitive_lod")
            if "routine_policy" in data:
                keys.add("routine_policy")
        elif schema_version == RUNNER_SCHEMA_VERSION_V66:
            keys.add("routine_policy")
            if "cognitive_lod" in data:
                keys.add("cognitive_lod")
            if "event_driven_cognition" in data:
                keys.add("event_driven_cognition")
        elif schema_version == RUNNER_SCHEMA_VERSION_V65:
            keys.add("event_driven_cognition")
            if "cognitive_lod" in data:
                keys.add("cognitive_lod")
        else:
            keys.add("cognitive_lod")
        _require_keys(data, keys, path="$")
        base_data = data["base_config"]
        if not isinstance(base_data, dict):
            raise RunnerSerializationError("invalid_object", "$.base_config")
        base_version = base_data.get("schema_version")
        if not isinstance(base_version, str):
            raise RunnerSerializationError(
                "invalid_string", "$.base_config.schema_version"
            )
        if base_version in {
            RUNNER_SCHEMA_VERSION_V64,
            RUNNER_SCHEMA_VERSION_V65,
            RUNNER_SCHEMA_VERSION_V66,
            RUNNER_SCHEMA_VERSION_V67,
            RUNNER_SCHEMA_VERSION_V68,
        }:
            raise RunnerSerializationError(
                "nested_wire_envelope", "$.base_config.schema_version"
            )
        if base_version not in SUPPORTED_RUNNER_SCHEMA_VERSIONS:
            raise RunnerSerializationError(
                "unsupported_version", "$.base_config.schema_version"
            )
        lod = (
            _decode_cognitive_lod(data["cognitive_lod"])
            if "cognitive_lod" in data
            else None
        )
        scheduler = (
            _decode_event_driven(data["event_driven_cognition"])
            if "event_driven_cognition" in data
            else None
        )
        routine = (
            _decode_routine_policy(data["routine_policy"])
            if "routine_policy" in data
            else None
        )
        hierarchical = (
            _decode_hierarchical_scheduler(data["hierarchical_scheduler"])
            if "hierarchical_scheduler" in data
            else None
        )
        model_routing = (
            _decode_model_routing(data["model_routing"])
            if "model_routing" in data
            else None
        )
        try:
            base_payload = _canonical_dumps(base_data)
        except (ValueError, RecursionError) as exc:
            raise RunnerSerializationError("invalid_json", "$.base_config") from exc
        try:
            base = decode_runner_config(base_payload)
        except RunnerSerializationError as exc:
            suffix = exc.path[1:] if exc.path.startswith("$") else exc.path
            raise RunnerSerializationError(
                exc.code, f"$.base_config{suffix}"
            ) from exc
        try:
            return replace(
                base,
                cognitive_lod=lod,
                event_driven_cognition=scheduler,
                routine_policy=routine,
                hierarchical_scheduler=hierarchical,
                model_routing=model_routing,
            )
        except ValueError as exc:
            if model_routing is not None:
                raise RunnerSerializationError(
                    "invalid_model_routing",
                    "$.model_routing",
                ) from exc
            if hierarchical is not None:
                raise RunnerSerializationError(
                    "invalid_hierarchical_scheduler",
                    "$.hierarchical_scheduler",
                ) from exc
            if routine is not None:
                raise RunnerSerializationError(
                    "invalid_routine_policy", "$.routine_policy"
                ) from exc
            raise RunnerSerializationError(
                "invalid_cognitive_lod", "$.cognitive_lod"
            ) from exc
    wire_schema_version = schema_version
    if schema_version == RUNNER_SCHEMA_VERSION_V33:
        has_lifecycle = "population_lifecycle" in data
        has_kinship = "kinship" in data
        has_dynamics = "environmental_dynamics" in data
        has_dependency_care = "dependency_care" in data
        has_developmental = "developmental_learning" in data
        has_mentorship = "mentorship" in data
        has_layers = "historical_memory_layers" in data
        if has_lifecycle:
            if has_mentorship:
                if has_developmental:
                    if has_dependency_care:
                        if has_kinship:
                            root_keys = (
                                (
                                    _RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE_AND_DYNAMICS
                                    if has_layers
                                    else _V33_NO_LAYERS_LIFECYCLE_ENV
                                )
                                if has_dynamics
                                else (
                                    _RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE
                                    if has_layers
                                    else _RUNNER_ROOT_KEYS_V33_NO_LAYERS_WITH_LIFECYCLE
                                )
                            )
                        else:
                            root_keys = (
                                (
                                    _RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                                    if has_layers
                                    else _V33_NO_LAYERS_LIFECYCLE_NO_KIN_ENV
                                )
                                if has_dynamics
                                else (
                                    _RUNNER_ROOT_KEYS_V33_WITH_LIFECYCLE_NO_KINSHIP
                                    if has_layers
                                    else _V33_NO_LAYERS_LIFECYCLE_NO_KIN
                                )
                            )
                    elif has_kinship:
                        root_keys = (
                            (
                                _RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE_AND_DYNAMICS
                                if has_layers
                                else _V33_NO_LAYERS_NO_CARE_ENV
                            )
                            if has_dynamics
                            else (
                                _RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE
                                if has_layers
                                else _RUNNER_ROOT_KEYS_V33_NO_LAYERS_NO_DEPENDENCY_CARE
                            )
                        )
                    else:
                        root_keys = (
                            (
                                _RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                                if has_layers
                                else _V33_NO_LAYERS_NO_CARE_NO_KIN_ENV
                            )
                            if has_dynamics
                            else (
                                _RUNNER_ROOT_KEYS_V33_NO_DEPENDENCY_CARE_NO_KINSHIP
                                if has_layers
                                else _V33_NO_LAYERS_NO_CARE_NO_KIN
                            )
                        )
                elif has_dependency_care:
                    if has_kinship:
                        root_keys = (
                            (
                                _RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS
                                if has_layers
                                else _V33_NO_LAYERS_NO_DEV_LIFECYCLE_ENV
                            )
                            if has_dynamics
                            else (
                                _RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE
                                if has_layers
                                else _V33_NO_LAYERS_NO_DEV_LIFECYCLE
                            )
                        )
                    else:
                        root_keys = (
                            (
                                _RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                                if has_layers
                                else _V33_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN_ENV
                            )
                            if has_dynamics
                            else (
                                _RUNNER_ROOT_KEYS_V33_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP
                                if has_layers
                                else _V33_NO_LAYERS_NO_DEV_LIFECYCLE_NO_KIN
                            )
                        )
                elif has_kinship:
                    root_keys = (
                        (
                            _RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS
                            if has_layers
                            else _V33_NO_LAYERS_NO_DEV_NO_CARE_ENV
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE
                            if has_layers
                            else _V33_NO_LAYERS_NO_DEV_NO_CARE
                        )
                    )
                else:
                    root_keys = (
                        (
                            _RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                            if has_layers
                            else _V33_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN_ENV
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V33_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP
                            if has_layers
                            else _V33_NO_LAYERS_NO_DEV_NO_CARE_NO_KIN
                        )
                    )
            elif has_developmental:
                if has_dependency_care:
                    if has_kinship:
                        root_keys = (
                            (
                                _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS
                                if has_layers
                                else _V33_NO_LAYERS_NO_MENTOR_LIFECYCLE_ENV
                            )
                            if has_dynamics
                            else (
                                _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE
                                if has_layers
                                else _V33_NO_LAYERS_NO_MENTOR_LIFECYCLE
                            )
                        )
                    else:
                        root_keys = (
                            (
                                _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                                if has_layers
                                else _V33_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN_ENV
                            )
                            if has_dynamics
                            else (
                                _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP
                                if has_layers
                                else _V33_NO_LAYERS_NO_MENTOR_LIFECYCLE_NO_KIN
                            )
                        )
                elif has_kinship:
                    root_keys = (
                        (
                            _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS
                            if has_layers
                            else _V33_NO_LAYERS_NO_MENTOR_NO_CARE_ENV
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE
                            if has_layers
                            else _V33_NO_LAYERS_NO_MENTOR_NO_CARE
                        )
                    )
                else:
                    root_keys = (
                        (
                            _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                            if has_layers
                            else _V33_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN_ENV
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP
                            if has_layers
                            else _V33_NO_LAYERS_NO_MENTOR_NO_CARE_NO_KIN
                        )
                    )
            elif has_dependency_care:
                if has_kinship:
                    root_keys = (
                        (
                            _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS
                            if has_layers
                            else _V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_ENV
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE
                            if has_layers
                            else _V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE
                        )
                    )
                else:
                    root_keys = (
                        (
                            _V33_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV
                            if has_layers
                            else _V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN_ENV
                        )
                        if has_dynamics
                        else (
                            _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP
                            if has_layers
                            else _V33_NO_LAYERS_NO_MENTOR_NO_DEV_LIFECYCLE_NO_KIN
                        )
                    )
            elif has_kinship:
                root_keys = (
                    (
                        _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS
                        if has_layers
                        else _V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_ENV
                    )
                    if has_dynamics
                    else (
                        _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE
                        if has_layers
                        else _V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE
                    )
                )
            else:
                root_keys = (
                    (
                        _V33_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV
                        if has_layers
                        else _V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV
                    )
                    if has_dynamics
                    else (
                        _RUNNER_ROOT_KEYS_V33_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP
                        if has_layers
                        else _V33_NO_LAYERS_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN
                    )
                )
        elif has_kinship:
            root_keys = (
                (
                    _RUNNER_ROOT_KEYS_V33_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS
                    if has_layers
                    else _V33_NO_LAYERS_CULTURAL_KINSHIP_ENV
                )
                if has_dynamics
                else (
                    _RUNNER_ROOT_KEYS_V33_CULTURAL_KINSHIP_ONLY
                    if has_layers
                    else _RUNNER_ROOT_KEYS_V33_NO_LAYERS_CULTURAL_KINSHIP_ONLY
                )
            )
        else:
            root_keys = (
                (
                    _RUNNER_ROOT_KEYS_V33_CULTURAL_ONLY_WITH_DYNAMICS
                    if has_layers
                    else _RUNNER_ROOT_KEYS_V33_NO_LAYERS_CULTURAL_ONLY_WITH_DYNAMICS
                )
                if has_dynamics
                else (
                    _RUNNER_ROOT_KEYS_V33_CULTURAL_ONLY
                    if has_layers
                    else _RUNNER_ROOT_KEYS_V33_NO_LAYERS_CULTURAL_ONLY
                )
            )
    elif schema_version == RUNNER_SCHEMA_VERSION_V34:
        root_keys = _v34_family_root_keys(
            has_lifecycle="population_lifecycle" in data,
            has_kinship="kinship" in data,
            has_dynamics="environmental_dynamics" in data,
            has_dependency_care="dependency_care" in data,
            has_developmental="developmental_learning" in data,
            has_mentorship="mentorship" in data,
            has_layers="historical_memory_layers" in data,
        )
    elif schema_version == RUNNER_SCHEMA_VERSION_V35:
        root_keys = _v35_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V36:
        root_keys = _v36_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V37:
        root_keys = _v37_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V38:
        root_keys = _v38_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V39:
        root_keys = _v39_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V40:
        root_keys = _v40_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V41:
        root_keys = _v41_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V42:
        root_keys = _v42_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V43:
        root_keys = _v43_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V44:
        root_keys = _v44_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V45:
        root_keys = _v45_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V46:
        root_keys = _v46_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V47:
        root_keys = _v47_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V48:
        root_keys = _v48_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V49:
        root_keys = _v49_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V50:
        root_keys = _v50_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V63:
        root_keys = _v63_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V62:
        root_keys = _v62_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V61:
        root_keys = _v61_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V60:
        root_keys = _v60_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V59:
        root_keys = _v59_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V58:
        root_keys = _v58_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V57:
        root_keys = _v57_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V56:
        root_keys = _v56_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V55:
        root_keys = _v55_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V54:
        root_keys = _v54_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V53:
        root_keys = _v53_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V52:
        root_keys = _v52_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V51:
        root_keys = _v51_family_root_keys(data)
    elif schema_version == RUNNER_SCHEMA_VERSION_V32:
        has_lifecycle = "population_lifecycle" in data
        has_kinship = "kinship" in data
        has_dynamics = "environmental_dynamics" in data
        has_dependency_care = "dependency_care" in data
        has_developmental = "developmental_learning" in data
        has_mentorship = "mentorship" in data
        if has_lifecycle:
            if has_mentorship:
                if has_developmental:
                    if has_dependency_care:
                        if has_kinship:
                            root_keys = (
                                _RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE_AND_DYNAMICS
                                if has_dynamics
                                else _RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE
                            )
                        else:
                            root_keys = (
                                _RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                                if has_dynamics
                                else _RUNNER_ROOT_KEYS_V32_WITH_LIFECYCLE_NO_KINSHIP
                            )
                    elif has_kinship:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE
                        )
                    else:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V32_NO_DEPENDENCY_CARE_NO_KINSHIP
                        )
                elif has_dependency_care:
                    if has_kinship:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE
                        )
                    else:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V32_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP
                        )
                elif has_kinship:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE
                    )
                else:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V32_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP
                    )
            elif has_developmental:
                if has_dependency_care:
                    if has_kinship:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE
                        )
                    else:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP  # noqa: E501
                        )
                elif has_kinship:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE
                    )
                else:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP  # noqa: E501
                    )
            elif has_dependency_care:
                if has_kinship:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE
                    )
                else:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP  # noqa: E501
                    )
            elif has_kinship:
                root_keys = (
                    _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE
                )
            else:
                root_keys = (
                    _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V32_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP  # noqa: E501
                )
        elif has_kinship:
            root_keys = (
                _RUNNER_ROOT_KEYS_V32_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V32_CULTURAL_KINSHIP_ONLY
            )
        else:
            root_keys = (
                _RUNNER_ROOT_KEYS_V32_CULTURAL_ONLY_WITH_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V32_CULTURAL_ONLY
            )
    elif schema_version == RUNNER_SCHEMA_VERSION_V31:
        has_lifecycle = "population_lifecycle" in data
        has_kinship = "kinship" in data
        has_dynamics = "environmental_dynamics" in data
        has_dependency_care = "dependency_care" in data
        has_developmental = "developmental_learning" in data
        has_mentorship = "mentorship" in data
        if has_lifecycle:
            if has_mentorship:
                if has_developmental:
                    if has_dependency_care:
                        if has_kinship:
                            root_keys = (
                                _RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_AND_DYNAMICS
                                if has_dynamics
                                else _RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE
                            )
                        else:
                            root_keys = (
                                _RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                                if has_dynamics
                                else _RUNNER_ROOT_KEYS_V31_WITH_LIFECYCLE_NO_KINSHIP
                            )
                    elif has_kinship:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE
                        )
                    else:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V31_NO_DEPENDENCY_CARE_NO_KINSHIP
                        )
                elif has_dependency_care:
                    if has_kinship:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE
                        )
                    else:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V31_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP
                        )
                elif has_kinship:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE
                    )
                else:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V31_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP
                    )
            elif has_developmental:
                if has_dependency_care:
                    if has_kinship:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE
                        )
                    else:
                        root_keys = (
                            _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                            if has_dynamics
                            else _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_WITH_LIFECYCLE_NO_KINSHIP  # noqa: E501
                        )
                elif has_kinship:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE
                    )
                else:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEPENDENCY_CARE_NO_KINSHIP  # noqa: E501
                    )
            elif has_dependency_care:
                if has_kinship:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE
                    )
                else:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP  # noqa: E501
                    )
            elif has_kinship:
                root_keys = (
                    _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE
                )
            else:
                root_keys = (
                    _V31_NO_MENTOR_NO_DEV_NO_CARE_NO_KIN_ENV
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V31_NO_MENTORSHIP_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP  # noqa: E501
                )
        elif has_kinship:
            root_keys = (
                _RUNNER_ROOT_KEYS_V31_CULTURAL_KINSHIP_ONLY_WITH_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V31_CULTURAL_KINSHIP_ONLY
            )
        else:
            root_keys = (
                _RUNNER_ROOT_KEYS_V31_CULTURAL_ONLY_WITH_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V31_CULTURAL_ONLY
            )
    elif schema_version == RUNNER_SCHEMA_VERSION_V30:
        has_kinship = "kinship" in data
        has_dynamics = "environmental_dynamics" in data
        has_dependency_care = "dependency_care" in data
        has_developmental = "developmental_learning" in data
        if has_developmental:
            if has_dependency_care:
                if has_kinship:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE
                    )
                else:
                    root_keys = (
                        _RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                        if has_dynamics
                        else _RUNNER_ROOT_KEYS_V30_WITH_LIFECYCLE_NO_KINSHIP
                    )
            elif has_kinship:
                root_keys = (
                    _RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE_AND_DYNAMICS
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE
                )
            else:
                root_keys = (
                    _RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V30_NO_DEPENDENCY_CARE_NO_KINSHIP
                )
        elif has_dependency_care:
            if has_kinship:
                root_keys = (
                    _RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE_AND_DYNAMICS
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE
                )
            else:
                root_keys = (
                    _RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V30_NO_DEV_WITH_LIFECYCLE_NO_KINSHIP
                )
        elif has_kinship:
            root_keys = (
                _RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE_AND_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE
            )
        else:
            root_keys = (
                _RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V30_NO_DEV_NO_DEPENDENCY_CARE_NO_KINSHIP
            )
    elif schema_version == RUNNER_SCHEMA_VERSION_V29:
        has_kinship = "kinship" in data
        has_dynamics = "environmental_dynamics" in data
        has_dependency_care = "dependency_care" in data
        if has_dependency_care:
            if has_kinship:
                root_keys = (
                    _RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_AND_DYNAMICS
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE
                )
            else:
                root_keys = (
                    _RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                    if has_dynamics
                    else _RUNNER_ROOT_KEYS_V29_WITH_LIFECYCLE_NO_KINSHIP
                )
        elif has_kinship:
            root_keys = (
                _RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_AND_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE
            )
        else:
            root_keys = (
                _RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_NO_KINSHIP_AND_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V29_NO_DEPENDENCY_CARE_NO_KINSHIP
            )
    elif schema_version == RUNNER_SCHEMA_VERSION_V28:
        has_kinship = "kinship" in data
        has_dynamics = "environmental_dynamics" in data
        if has_kinship:
            root_keys = (
                _RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_AND_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE
            )
        else:
            root_keys = (
                _RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP_AND_DYNAMICS
                if has_dynamics
                else _RUNNER_ROOT_KEYS_V28_WITH_LIFECYCLE_NO_KINSHIP
            )
    elif schema_version == RUNNER_SCHEMA_VERSION_V27:
        with_lifecycle = "population_lifecycle" in data
        if with_lifecycle:
            root_keys = (
                _RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE_AND_DYNAMICS
                if "environmental_dynamics" in data
                else _RUNNER_ROOT_KEYS_V27_WITH_LIFECYCLE
            )
        else:
            root_keys = (
                _RUNNER_ROOT_KEYS_V27_KINSHIP_ONLY_WITH_DYNAMICS
                if "environmental_dynamics" in data
                else _RUNNER_ROOT_KEYS_V27_KINSHIP_ONLY
            )
    elif schema_version == RUNNER_SCHEMA_VERSION_V26:
        root_keys = (
            _RUNNER_ROOT_KEYS_V26_WITH_DYNAMICS
            if "environmental_dynamics" in data
            else _RUNNER_ROOT_KEYS_V26
        )
    elif schema_version == RUNNER_SCHEMA_VERSION_V25:
        root_keys = (
            _RUNNER_ROOT_KEYS_V25_WITH_DYNAMICS
            if "environmental_dynamics" in data
            else _RUNNER_ROOT_KEYS_V25
        )
    elif schema_version == RUNNER_SCHEMA_VERSION_V24:
        root_keys = (
            _RUNNER_ROOT_KEYS_V24_WITH_DYNAMICS
            if "environmental_dynamics" in data
            else _RUNNER_ROOT_KEYS_V24
        )
    elif schema_version == RUNNER_SCHEMA_VERSION_V23:
        root_keys = (
            _RUNNER_ROOT_KEYS_V23_WITH_DYNAMICS
            if "environmental_dynamics" in data
            else _RUNNER_ROOT_KEYS_V23
        )
    elif schema_version == RUNNER_SCHEMA_VERSION_V14:
        root_keys = _RUNNER_ROOT_KEYS_V14
    elif schema_version in {
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
    }:
        root_keys = (
            _RUNNER_ROOT_KEYS_V14
            if "environmental_dynamics" in data
            else _RUNNER_ROOT_KEYS_V4
        )
    elif schema_version in {
        RUNNER_SCHEMA_VERSION_V4,
        RUNNER_SCHEMA_VERSION_V5,
        RUNNER_SCHEMA_VERSION_V6,
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
    }:
        root_keys = _RUNNER_ROOT_KEYS_V4
    elif schema_version == RUNNER_SCHEMA_VERSION_V3:
        root_keys = _RUNNER_ROOT_KEYS_V3
    else:
        root_keys = _RUNNER_ROOT_KEYS_LEGACY
    _require_keys(data, root_keys, path="$")
    mortality_policy = _str_field(data, "mortality_policy_version", path="$")
    if wire_schema_version in {
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        schema_version = RUNNER_SCHEMA_VERSION_V43
    if mortality_policy != MORTALITY_POLICY_VERSION:
        raise RunnerSerializationError(
            "unsupported_version", "$.mortality_policy_version"
        )
    scenario_raw = data["scenario"]
    provider_raw = data["provider"]
    agents_raw = data["agents"]
    stop_raw = data["stop_policy"]
    persistence_raw = data["persistence"]
    if not isinstance(scenario_raw, dict):
        raise RunnerSerializationError("invalid_object", "$.scenario")
    if not isinstance(provider_raw, dict):
        raise RunnerSerializationError("invalid_object", "$.provider")
    if not isinstance(agents_raw, list):
        raise RunnerSerializationError("invalid_array", "$.agents")
    if not isinstance(stop_raw, dict):
        raise RunnerSerializationError("invalid_object", "$.stop_policy")
    if not isinstance(persistence_raw, dict):
        raise RunnerSerializationError("invalid_object", "$.persistence")
    _require_keys(
        stop_raw,
        {
            "max_ticks",
            "stop_on_all_agents_terminal",
            "allow_injected_stop",
            "allow_cancellation",
        },
        path="$.stop_policy",
    )
    _require_keys(persistence_raw, {"durable", "checkpoint"}, path="$.persistence")
    checkpoint_raw = persistence_raw["checkpoint"]
    if not isinstance(checkpoint_raw, dict):
        raise RunnerSerializationError("invalid_object", "$.persistence.checkpoint")
    _require_keys(
        checkpoint_raw, {"enabled", "cadence_ticks"}, path="$.persistence.checkpoint"
    )
    experiment: ExperimentAssignmentRef | None = None
    experiment_raw = data["experiment"]
    if experiment_raw is not None:
        if not isinstance(experiment_raw, dict):
            raise RunnerSerializationError("invalid_object", "$.experiment")
        _require_keys(
            experiment_raw,
            {"experiment_id", "condition_id", "replicate_index", "seed_ordinal"},
            path="$.experiment",
        )
        try:
            experiment = ExperimentAssignmentRef(
                experiment_id=_str_field(
                    experiment_raw, "experiment_id", path="$.experiment"
                ),
                condition_id=_str_field(
                    experiment_raw, "condition_id", path="$.experiment"
                ),
                replicate_index=_nonneg_int_field(
                    experiment_raw, "replicate_index", path="$.experiment"
                ),
                seed_ordinal=_nonneg_int_field(
                    experiment_raw, "seed_ordinal", path="$.experiment"
                ),
            )
        except (TypeError, ValueError) as exc:
            raise RunnerSerializationError("invalid_model", "$.experiment") from exc
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V3,
        RUNNER_SCHEMA_VERSION_V4,
        RUNNER_SCHEMA_VERSION_V5,
        RUNNER_SCHEMA_VERSION_V6,
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        capability_flags = _decode_capability_flags(
            data["capability_flags"], path="$.capability_flags"
        )
    else:
        # Legacy v1/v2 decode upgrades to default-off flags.
        capability_flags = V2CapabilityFlags()
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        v3_capability_flags = _decode_v3_capability_flags(
            data["v3_capability_flags"], path="$.v3_capability_flags"
        )
        _LOG.debug(
            "runner_config_decode_v3_flags schema_version=%s flag_count=%s",
            schema_version,
            len(v3_capability_flags.enabled_names()),
        )
    else:
        # Legacy v1-v22 decode upgrades to default-off V3 flags.
        v3_capability_flags = V3CapabilityFlags()
        _LOG.debug(
            "runner_config_v3_flags_synthesized schema_version=%s",
            schema_version,
        )
    if wire_schema_version in V4_RUNNER_SCHEMA_VERSIONS:
        v4_capability_flags = _decode_v4_capability_flags(
            data["v4_capability_flags"], path="$.v4_capability_flags"
        )
        _LOG.debug(
            "runner_config_decode_v4_flags schema_version=%s flag_count=%s",
            wire_schema_version,
            len(v4_capability_flags.enabled_names()),
        )
    else:
        # Legacy v1-v55 decode upgrades to default-off V4 flags.
        v4_capability_flags = V4CapabilityFlags()
        _LOG.debug(
            "runner_config_v4_flags_synthesized schema_version=%s",
            schema_version,
        )
    if wire_schema_version == RUNNER_SCHEMA_VERSION_V57:
        try:
            measurement_instruments = decode_measurement_instruments(
                data["measurement_instruments"]
            )
        except MeasurementConfigError as exc:
            raise RunnerSerializationError(exc.code, exc.path) from exc
        _LOG.debug(
            "runner_config_decode_measurement schema_version=%s "
            "instrument_count=%s reference_count=%s",
            wire_schema_version,
            len(measurement_instruments.instruments),
            len(measurement_instruments.references),
        )
        disease_mechanics = None
    elif wire_schema_version in {
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
    }:
        try:
            disease_mechanics = decode_disease_mechanics(data["disease_mechanics"])
        except DiseaseConfigError as exc:
            raise RunnerSerializationError(exc.code, exc.path) from exc
        _LOG.debug(
            "runner_config_decode_disease schema_version=%s founder_count=%s",
            wire_schema_version,
            len(disease_mechanics.initial_latent_entity_ids),
        )
        if "measurement_instruments" in data:
            try:
                measurement_instruments = decode_measurement_instruments(
                    data["measurement_instruments"]
                )
            except MeasurementConfigError as exc:
                raise RunnerSerializationError(exc.code, exc.path) from exc
            _LOG.debug(
                "runner_config_decode_measurement schema_version=%s "
                "instrument_count=%s reference_count=%s",
                wire_schema_version,
                len(measurement_instruments.instruments),
                len(measurement_instruments.references),
            )
        else:
            measurement_instruments = None
    elif wire_schema_version in {
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        try:
            ecological_resources = decode_ecological_resources(
                data["ecological_resources"]
            )
        except EcologicalResourcesConfigError as exc:
            raise RunnerSerializationError(exc.code, exc.path) from exc
        _LOG.debug(
            "runner_config_decode_ecological_resources schema_version=%s "
            "managed_count=%s",
            wire_schema_version,
            len(ecological_resources.nodes),
        )
        if (
            wire_schema_version
            in OVEREXPLOITATION_FAMILY_RUNNER_SCHEMA_VERSIONS
        ):
            try:
                overexploitation = decode_overexploitation(
                    data["overexploitation"]
                )
            except OverexploitationConfigError as exc:
                raise RunnerSerializationError(exc.code, exc.path) from exc
            _LOG.debug(
                "runner_config_decode_overexploitation schema_version=%s "
                "policy_id=%s",
                wire_schema_version,
                overexploitation.policy_id,
            )
        elif "overexploitation" in data:
            try:
                overexploitation = decode_overexploitation(
                    data["overexploitation"]
                )
            except OverexploitationConfigError as exc:
                raise RunnerSerializationError(exc.code, exc.path) from exc
            _LOG.debug(
                "runner_config_decode_overexploitation schema_version=%s "
                "policy_id=%s",
                wire_schema_version,
                overexploitation.policy_id,
            )
        else:
            overexploitation = None
        if wire_schema_version == RUNNER_SCHEMA_VERSION_V62:
            try:
                commons_governance = decode_commons_governance(
                    data["commons_governance"]
                )
            except CommonsGovernanceConfigError as exc:
                raise RunnerSerializationError(exc.code, exc.path) from exc
            _LOG.debug(
                "runner_config_decode_commons_governance schema_version=%s "
                "policy_id=%s stock_count=%s",
                wire_schema_version,
                commons_governance.policy_id,
                len(commons_governance.stock_ids),
            )
        elif "commons_governance" in data:
            try:
                commons_governance = decode_commons_governance(
                    data["commons_governance"]
                )
            except CommonsGovernanceConfigError as exc:
                raise RunnerSerializationError(exc.code, exc.path) from exc
            _LOG.debug(
                "runner_config_decode_commons_governance schema_version=%s "
                "policy_id=%s stock_count=%s",
                wire_schema_version,
                commons_governance.policy_id,
                len(commons_governance.stock_ids),
            )
        else:
            commons_governance = None
        if wire_schema_version == RUNNER_SCHEMA_VERSION_V63:
            try:
                disasters = decode_disasters(data["disasters"])
            except DisastersConfigError as exc:
                raise RunnerSerializationError(exc.code, exc.path) from exc
            _LOG.debug(
                "runner_config_decode_disasters schema_version=%s "
                "rule_count=%s schedule_count=%s",
                wire_schema_version,
                len(disasters.rules),
                len(disasters.schedule),
            )
        else:
            disasters = None
        if "measurement_instruments" in data:
            try:
                measurement_instruments = decode_measurement_instruments(
                    data["measurement_instruments"]
                )
            except MeasurementConfigError as exc:
                raise RunnerSerializationError(exc.code, exc.path) from exc
            _LOG.debug(
                "runner_config_decode_measurement schema_version=%s "
                "instrument_count=%s reference_count=%s",
                wire_schema_version,
                len(measurement_instruments.instruments),
                len(measurement_instruments.references),
            )
        else:
            measurement_instruments = None
        if "disease_mechanics" in data:
            try:
                disease_mechanics = decode_disease_mechanics(
                    data["disease_mechanics"]
                )
            except DiseaseConfigError as exc:
                raise RunnerSerializationError(exc.code, exc.path) from exc
            _LOG.debug(
                "runner_config_decode_disease schema_version=%s founder_count=%s",
                wire_schema_version,
                len(disease_mechanics.initial_latent_entity_ids),
            )
        else:
            disease_mechanics = None
    else:
        measurement_instruments = None
        disease_mechanics = None
        ecological_resources = None
        overexploitation = None
        commons_governance = None
        disasters = None
    if wire_schema_version == RUNNER_SCHEMA_VERSION_V59:
        try:
            medical_beliefs = decode_medical_beliefs(data["medical_beliefs"])
        except MedicalBeliefsConfigError as exc:
            raise RunnerSerializationError(exc.code, exc.path) from exc
        _LOG.debug(
            "runner_config_decode_medical_beliefs schema_version=%s policy_id=%s",
            wire_schema_version,
            medical_beliefs.policy_id,
        )
    elif (
        wire_schema_version
        in {
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "medical_beliefs" in data
    ):
        try:
            medical_beliefs = decode_medical_beliefs(data["medical_beliefs"])
        except MedicalBeliefsConfigError as exc:
            raise RunnerSerializationError(exc.code, exc.path) from exc
        _LOG.debug(
            "runner_config_decode_medical_beliefs schema_version=%s policy_id=%s",
            wire_schema_version,
            medical_beliefs.policy_id,
        )
    else:
        medical_beliefs = None
    if wire_schema_version not in {
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        ecological_resources = None
        overexploitation = None
        commons_governance = None
        disasters = None
    else:
        if (
            wire_schema_version
            not in OVEREXPLOITATION_ALLOWED_RUNNER_SCHEMA_VERSIONS
        ):
            overexploitation = None
        if (
            wire_schema_version
            not in COMMONS_GOVERNANCE_ALLOWED_RUNNER_SCHEMA_VERSIONS
        ):
            commons_governance = None
        if wire_schema_version != RUNNER_SCHEMA_VERSION_V63:
            disasters = None
    if schema_version == RUNNER_SCHEMA_VERSION_V27 or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V28,
            RUNNER_SCHEMA_VERSION_V29,
            RUNNER_SCHEMA_VERSION_V30,
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "kinship" in data
    ):
        kinship = _decode_kinship(data["kinship"], path="$.kinship")
        _LOG.info(
            "runner_config_decode_kinship schema_version=%s edge_count=%s "
            "perception_mode=%s generational_population=%s",
            schema_version,
            len(kinship.bootstrap_edges),
            kinship.perception_mode,
            v3_capability_flags.generational_population,
        )
    else:
        kinship = None
    if schema_version == RUNNER_SCHEMA_VERSION_V28 or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V29,
            RUNNER_SCHEMA_VERSION_V30,
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "dependency_care" in data
    ):
        dependency_care = _decode_dependency_care(
            data["dependency_care"], path="$.dependency_care"
        )
        _LOG.info(
            "runner_config_decode_dependency_care schema_version=%s "
            "enabled_needs=%s caregiving_cognition_mode=%s perception_mode=%s",
            schema_version,
            list(dependency_care.enabled_needs),
            dependency_care.caregiving_cognition_mode,
            dependency_care.perception_mode,
        )
    else:
        dependency_care = None
    if schema_version == RUNNER_SCHEMA_VERSION_V29 or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V30,
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "developmental_learning" in data
    ):
        developmental_learning = _decode_developmental_learning(
            data["developmental_learning"], path="$.developmental_learning"
        )
        _LOG.info(
            "runner_config_decode_developmental_learning schema_version=%s "
            "enabled_domains=%s enabled_sources=%s "
            "developmental_learning_mode=%s applicability=%s "
            "learner_species_defaults_id=%s",
            schema_version,
            list(developmental_learning.enabled_domains),
            list(developmental_learning.enabled_sources),
            developmental_learning.developmental_learning_mode,
            developmental_learning.applicability,
            developmental_learning.learner_species_defaults_id,
        )
    else:
        developmental_learning = None
    if schema_version == RUNNER_SCHEMA_VERSION_V30:
        mentorship = _decode_mentorship(data["mentorship"], path="$.mentorship")
        _LOG.info(
            "runner_config_decode_mentorship schema_version=%s "
            "content_kind_count=%s bond_policy_form_after=%s max_hop_depth=%s "
            "mentorship_mode=%s applicability=%s",
            schema_version,
            len(mentorship.enabled_content_kinds),
            mentorship.bond_policy.form_after_successful_acts,
            mentorship.lineage_policy.max_hop_depth,
            mentorship.mentorship_mode,
            mentorship.applicability,
        )
    elif (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "mentorship" in data
    ):
        mentorship = _decode_mentorship(data["mentorship"], path="$.mentorship")
        _LOG.info(
            "runner_config_decode_mentorship schema_version=%s "
            "content_kind_count=%s bond_policy_form_after=%s max_hop_depth=%s "
            "mentorship_mode=%s applicability=%s",
            schema_version,
            len(mentorship.enabled_content_kinds),
            mentorship.bond_policy.form_after_successful_acts,
            mentorship.lineage_policy.max_hop_depth,
            mentorship.mentorship_mode,
            mentorship.applicability,
        )
    else:
        mentorship = None
        _LOG.debug(
            "runner_config_decode_mentorship_absent schema_version=%s "
            "mentorship_active=%s",
            schema_version,
            False,
        )
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
    } or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "cultural_feature_provenance" in data
    ):
        cultural_feature_provenance = _decode_cultural_feature_provenance(
            data["cultural_feature_provenance"],
            path="$.cultural_feature_provenance",
        )
        _LOG.info(
            "runner_config_decode_cultural_feature_provenance schema_version=%s "
            "feature_kind_count=%s channel_count=%s mutation_allowed=%s "
            "recombination_allowed=%s applicability=%s",
            schema_version,
            len(cultural_feature_provenance.enabled_feature_kinds),
            len(cultural_feature_provenance.enabled_provenance_channels),
            cultural_feature_provenance.mutation_policy.allow_mutation,
            cultural_feature_provenance.recombination_policy.allow_recombination,
            cultural_feature_provenance.applicability,
        )
    else:
        cultural_feature_provenance = None
        _LOG.debug(
            "runner_config_decode_cultural_feature_provenance_absent "
            "schema_version=%s cultural_feature_active=%s",
            schema_version,
            False,
        )
    if schema_version == RUNNER_SCHEMA_VERSION_V32 or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "historical_memory_layers" in data
    ):
        historical_memory_layers = _decode_historical_memory_layers(
            data["historical_memory_layers"],
            path="$.historical_memory_layers",
        )
        _LOG.debug(
            "runner_config_decode_historical_memory_layers schema_version=%s "
            "historical_memory_layers_present=%s max_communicative_hops=%s "
            "witness_definition=%s",
            schema_version,
            True,
            historical_memory_layers.max_communicative_hops,
            historical_memory_layers.witness_definition,
        )
    else:
        historical_memory_layers = None
        _LOG.debug(
            "runner_config_decode_historical_memory_layers_absent "
            "schema_version=%s historical_memory_layers_present=%s",
            schema_version,
            False,
        )
    if (
        wire_schema_version
        in {
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "generational_narratives" in data
    ):
        generational_narratives = _decode_generational_narratives(
            data["generational_narratives"],
            path="$.generational_narratives",
        )
        _LOG.debug(
            "runner_config_decode_generational_narratives schema_version=%s "
            "present=%s mode=%s max_witnesses=%s max_records=%s "
            "max_transitions=%s",
            schema_version,
            True,
            generational_narratives.generational_narratives_mode,
            generational_narratives.max_witnesses,
            generational_narratives.max_records,
            generational_narratives.max_transitions,
        )
    else:
        generational_narratives = None
        _LOG.debug(
            "runner_config_decode_generational_narratives_absent "
            "schema_version=%s present=%s",
            schema_version,
            False,
        )
    if "generational_run" in data:
        if wire_schema_version not in {
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }:
            raise RunnerSerializationError("unexpected_key", "$.generational_run")
        generational_run = decode_generational_run(
            data["generational_run"], path="$.generational_run"
        )
        _LOG.info(
            "runner_config_decode_generational_run schema_version=%s "
            "max_generation_index=%s stop_on_extinction=%s "
            "criterion_count=%s criterion_cadence_ticks=%s "
            "historical_checkpoint_cadence_ticks=%s "
            "sample_on_generation_change=%s",
            schema_version,
            generational_run.max_generation_index,
            generational_run.stop_on_extinction,
            len(generational_run.experiment_criteria),
            generational_run.criterion_cadence_ticks,
            generational_run.historical_checkpoint_cadence_ticks,
            generational_run.sample_on_generation_change,
        )
    else:
        generational_run = None
        _LOG.debug(
            "runner_config_decode_generational_run_absent schema_version=%s",
            schema_version,
        )
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
    } or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "durable_records" in data
    ):
        durable_records = _decode_durable_records(
            data["durable_records"],
            path="$.durable_records",
        )
        _LOG.debug(
            "runner_config_decode_durable_records schema_version=%s "
            "durable_records_present=%s genre_count=%s default_fidelity=%s",
            schema_version,
            True,
            len(durable_records.enabled_genres),
            durable_records.copy_fidelity_policy.default_fidelity,
        )
    else:
        durable_records = None
        _LOG.debug(
            "runner_config_decode_durable_records_absent "
            "schema_version=%s durable_records_present=%s",
            schema_version,
            False,
        )
    if schema_version == RUNNER_SCHEMA_VERSION_V34 or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "knowledge_repositories" in data
    ):
        knowledge_repositories = _decode_knowledge_repositories(
            data["knowledge_repositories"],
            path="$.knowledge_repositories",
        )
        _LOG.debug(
            "runner_config_decode_knowledge_repositories schema_version=%s "
            "knowledge_repositories_present=%s default_access_mode=%s "
            "perception_mode=%s",
            schema_version,
            True,
            knowledge_repositories.access_policy.default_access_mode,
            knowledge_repositories.perception_mode,
        )
    else:
        knowledge_repositories = None
        _LOG.debug(
            "runner_config_decode_knowledge_repositories_absent "
            "schema_version=%s knowledge_repositories_present=%s",
            schema_version,
            False,
        )
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V37,
    } or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "knowledge_genealogy" in data
    ):
        knowledge_genealogy = _decode_knowledge_genealogy(
            data["knowledge_genealogy"],
            path="$.knowledge_genealogy",
        )
        _LOG.debug(
            "runner_config_decode_knowledge_genealogy schema_version=%s "
            "knowledge_genealogy_present=%s kind_count=%s max_hop_depth=%s",
            schema_version,
            True,
            len(knowledge_genealogy.enabled_kinds),
            knowledge_genealogy.lineage_policy.max_hop_depth,
        )
    else:
        knowledge_genealogy = None
        _LOG.debug(
            "runner_config_decode_knowledge_genealogy_absent "
            "schema_version=%s knowledge_genealogy_present=%s",
            schema_version,
            False,
        )
    if schema_version not in {
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    } or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "bounded_experimentation" not in data
    ):
        _LOG.debug(
            "runner_config_decode_bounded_experimentation schema_version=%s "
            "present=%s law_count=%s",
            schema_version,
            False,
            0,
        )
    if schema_version != RUNNER_SCHEMA_VERSION_V37 and not (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "technique_lifecycle" in data
    ):
        _LOG.debug(
            "runner_config_decode_technique_lifecycle schema_version=%s "
            "present=%s anchor_count=%s diffusion_window_ticks=%s rare_max=%s "
            "rediscovery_latch_ticks=%s",
            schema_version,
            False,
            0,
            0,
            0,
            0,
        )
    if schema_version != RUNNER_SCHEMA_VERSION_V38 and not (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "possession_succession" in data
    ):
        _LOG.debug(
            "runner_config_decode_possession_succession schema_version=%s "
            "present=%s custody_mechanism=%s",
            schema_version,
            False,
            "absent",
        )
    if schema_version != RUNNER_SCHEMA_VERSION_V39 and not (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and "structured_commitments" in data
    ):
        _LOG.debug(
            "runner_config_decode_structured_commitments present=%s "
            "policy_id=%s horizon_ticks=%s",
            False,
            "absent",
            0,
        )
    if schema_version not in {
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    } or (
        schema_version in {RUNNER_SCHEMA_VERSION_V42, RUNNER_SCHEMA_VERSION_V43}
        and "subjective_valuation" not in data
    ):
        _LOG.debug(
            "runner_config_decode_subjective_valuation present=%s "
            "policy_id=%s horizon_ticks=%s max_bundle=%s",
            False,
            "absent",
            0,
            0,
        )
    if schema_version not in {
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    } or (
        schema_version in {RUNNER_SCHEMA_VERSION_V42, RUNNER_SCHEMA_VERSION_V43}
        and "resource_exchange_profile" not in data
    ):
        _LOG.debug(
            "runner_config_decode_resource_exchange_profile present=%s "
            "policy_id=%s acceptance_window_ticks=%s",
            False,
            "absent",
            0,
        )
    if schema_version not in {
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        _LOG.debug(
            "runner_config_decode_collective_projects present=%s "
            "policy_id=%s idle_ticks=%s",
            False,
            "absent",
            0,
        )
    if schema_version != RUNNER_SCHEMA_VERSION_V43:
        _LOG.debug(
            "runner_config_decode_public_goods present=%s policy_id=%s decay_millis=%s",
            False,
            "absent",
            0,
        )
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    } and (
        schema_version
        not in {
            RUNNER_SCHEMA_VERSION_V27,
            RUNNER_SCHEMA_VERSION_V28,
            RUNNER_SCHEMA_VERSION_V29,
            RUNNER_SCHEMA_VERSION_V30,
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        or v3_capability_flags.generational_population
    ):
        population_lifecycle = _decode_population_lifecycle(
            data["population_lifecycle"],
            path="$.population_lifecycle",
            schema_version=(
                wire_schema_version
                if wire_schema_version
                in {
                    RUNNER_SCHEMA_VERSION_V44,
                    RUNNER_SCHEMA_VERSION_V45,
                    RUNNER_SCHEMA_VERSION_V46,
                    RUNNER_SCHEMA_VERSION_V47,
                    RUNNER_SCHEMA_VERSION_V48,
                    RUNNER_SCHEMA_VERSION_V49,
                    RUNNER_SCHEMA_VERSION_V50,
                    RUNNER_SCHEMA_VERSION_V51,
                    RUNNER_SCHEMA_VERSION_V52,
                    RUNNER_SCHEMA_VERSION_V53,
                    RUNNER_SCHEMA_VERSION_V54,
                    RUNNER_SCHEMA_VERSION_V55,
                    RUNNER_SCHEMA_VERSION_V56,
                    RUNNER_SCHEMA_VERSION_V57,
                    RUNNER_SCHEMA_VERSION_V58,
                    RUNNER_SCHEMA_VERSION_V59,
                    RUNNER_SCHEMA_VERSION_V60,
                    RUNNER_SCHEMA_VERSION_V61,
                    RUNNER_SCHEMA_VERSION_V62,
                    RUNNER_SCHEMA_VERSION_V63,
                }
                else (
                    schema_version
                    if schema_version
                    not in {
                        RUNNER_SCHEMA_VERSION_V27,
                        RUNNER_SCHEMA_VERSION_V28,
                        RUNNER_SCHEMA_VERSION_V29,
                        RUNNER_SCHEMA_VERSION_V30,
                        RUNNER_SCHEMA_VERSION_V31,
                        RUNNER_SCHEMA_VERSION_V32,
                        RUNNER_SCHEMA_VERSION_V33,
                        RUNNER_SCHEMA_VERSION_V34,
                        RUNNER_SCHEMA_VERSION_V35,
                        RUNNER_SCHEMA_VERSION_V36,
                        RUNNER_SCHEMA_VERSION_V37,
                        RUNNER_SCHEMA_VERSION_V38,
                        RUNNER_SCHEMA_VERSION_V39,
                        RUNNER_SCHEMA_VERSION_V40,
                        RUNNER_SCHEMA_VERSION_V41,
                        RUNNER_SCHEMA_VERSION_V42,
                        RUNNER_SCHEMA_VERSION_V43,
                    }
                    else RUNNER_SCHEMA_VERSION_V26
                )
            ),
        )
        _LOG.debug(
            "runner_config_decode_population_lifecycle schema_version=%s "
            "policy_id=%s developmental_extensions=%s",
            schema_version,
            population_lifecycle.demographic_policy_id,
            population_lifecycle.has_developmental_extensions(),
        )
    else:
        population_lifecycle = None
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
    } or (
        schema_version
        in {
            RUNNER_SCHEMA_VERSION_V27,
            RUNNER_SCHEMA_VERSION_V28,
            RUNNER_SCHEMA_VERSION_V29,
            RUNNER_SCHEMA_VERSION_V30,
            RUNNER_SCHEMA_VERSION_V31,
            RUNNER_SCHEMA_VERSION_V32,
            RUNNER_SCHEMA_VERSION_V33,
            RUNNER_SCHEMA_VERSION_V34,
            RUNNER_SCHEMA_VERSION_V35,
            RUNNER_SCHEMA_VERSION_V36,
            RUNNER_SCHEMA_VERSION_V37,
            RUNNER_SCHEMA_VERSION_V38,
            RUNNER_SCHEMA_VERSION_V39,
            RUNNER_SCHEMA_VERSION_V40,
            RUNNER_SCHEMA_VERSION_V41,
            RUNNER_SCHEMA_VERSION_V42,
            RUNNER_SCHEMA_VERSION_V43,
            RUNNER_SCHEMA_VERSION_V44,
            RUNNER_SCHEMA_VERSION_V45,
            RUNNER_SCHEMA_VERSION_V46,
            RUNNER_SCHEMA_VERSION_V47,
            RUNNER_SCHEMA_VERSION_V48,
            RUNNER_SCHEMA_VERSION_V49,
            RUNNER_SCHEMA_VERSION_V50,
            RUNNER_SCHEMA_VERSION_V51,
            RUNNER_SCHEMA_VERSION_V52,
            RUNNER_SCHEMA_VERSION_V53,
            RUNNER_SCHEMA_VERSION_V54,
            RUNNER_SCHEMA_VERSION_V55,
            RUNNER_SCHEMA_VERSION_V56,
            RUNNER_SCHEMA_VERSION_V57,
            RUNNER_SCHEMA_VERSION_V58,
            RUNNER_SCHEMA_VERSION_V59,
            RUNNER_SCHEMA_VERSION_V60,
            RUNNER_SCHEMA_VERSION_V61,
            RUNNER_SCHEMA_VERSION_V62,
            RUNNER_SCHEMA_VERSION_V63,
        }
        and v3_capability_flags.generational_population
    ):
        new_agent_initialization = _decode_new_agent_initialization(
            data["new_agent_initialization"], path="$.new_agent_initialization"
        )
        _LOG.debug(
            "runner_config_decode_new_agent_initialization schema_version=%s "
            "key_count=%s",
            schema_version,
            len(data["new_agent_initialization"]),
        )
    elif schema_version == RUNNER_SCHEMA_VERSION_V24:
        from simulation.new_agent_initialization import (
            default_new_agent_initialization_spec,
        )

        new_agent_initialization = default_new_agent_initialization_spec()
        _LOG.debug(
            "runner_config_new_agent_initialization_synthesized schema_version=%s",
            schema_version,
        )
    else:
        new_agent_initialization = None
    if schema_version in {
        RUNNER_SCHEMA_VERSION_V4,
        RUNNER_SCHEMA_VERSION_V5,
        RUNNER_SCHEMA_VERSION_V6,
        RUNNER_SCHEMA_VERSION_V7,
        RUNNER_SCHEMA_VERSION_V8,
        RUNNER_SCHEMA_VERSION_V9,
        RUNNER_SCHEMA_VERSION_V10,
        RUNNER_SCHEMA_VERSION_V11,
        RUNNER_SCHEMA_VERSION_V12,
        RUNNER_SCHEMA_VERSION_V13,
        RUNNER_SCHEMA_VERSION_V14,
        RUNNER_SCHEMA_VERSION_V15,
        RUNNER_SCHEMA_VERSION_V16,
        RUNNER_SCHEMA_VERSION_V17,
        RUNNER_SCHEMA_VERSION_V18,
        RUNNER_SCHEMA_VERSION_V19,
        RUNNER_SCHEMA_VERSION_V20,
        RUNNER_SCHEMA_VERSION_V21,
        RUNNER_SCHEMA_VERSION_V22,
        RUNNER_SCHEMA_VERSION_V23,
        RUNNER_SCHEMA_VERSION_V24,
        RUNNER_SCHEMA_VERSION_V25,
        RUNNER_SCHEMA_VERSION_V26,
        RUNNER_SCHEMA_VERSION_V27,
        RUNNER_SCHEMA_VERSION_V28,
        RUNNER_SCHEMA_VERSION_V29,
        RUNNER_SCHEMA_VERSION_V30,
        RUNNER_SCHEMA_VERSION_V31,
        RUNNER_SCHEMA_VERSION_V32,
        RUNNER_SCHEMA_VERSION_V33,
        RUNNER_SCHEMA_VERSION_V34,
        RUNNER_SCHEMA_VERSION_V35,
        RUNNER_SCHEMA_VERSION_V36,
        RUNNER_SCHEMA_VERSION_V37,
        RUNNER_SCHEMA_VERSION_V38,
        RUNNER_SCHEMA_VERSION_V39,
        RUNNER_SCHEMA_VERSION_V40,
        RUNNER_SCHEMA_VERSION_V41,
        RUNNER_SCHEMA_VERSION_V42,
        RUNNER_SCHEMA_VERSION_V43,
        RUNNER_SCHEMA_VERSION_V44,
        RUNNER_SCHEMA_VERSION_V45,
        RUNNER_SCHEMA_VERSION_V46,
        RUNNER_SCHEMA_VERSION_V47,
        RUNNER_SCHEMA_VERSION_V48,
        RUNNER_SCHEMA_VERSION_V49,
        RUNNER_SCHEMA_VERSION_V50,
        RUNNER_SCHEMA_VERSION_V51,
        RUNNER_SCHEMA_VERSION_V52,
        RUNNER_SCHEMA_VERSION_V53,
        RUNNER_SCHEMA_VERSION_V54,
        RUNNER_SCHEMA_VERSION_V55,
        RUNNER_SCHEMA_VERSION_V56,
        RUNNER_SCHEMA_VERSION_V57,
        RUNNER_SCHEMA_VERSION_V58,
        RUNNER_SCHEMA_VERSION_V59,
        RUNNER_SCHEMA_VERSION_V60,
        RUNNER_SCHEMA_VERSION_V61,
        RUNNER_SCHEMA_VERSION_V62,
        RUNNER_SCHEMA_VERSION_V63,
    }:
        cognition_trace = _decode_cognition_trace(
            data["cognition_trace"], path="$.cognition_trace"
        )
    else:
        # Legacy v1/v2/v3 decode upgrades to disabled tracing.
        cognition_trace = CognitionTraceSpec()
    agents_list: list[AgentRunnerSpec] = []
    for index, item in enumerate(agents_raw):
        if not isinstance(item, dict):
            raise RunnerSerializationError("invalid_object", f"$.agents[{index}]")
        agents_list.append(
            _decode_agent(
                item,
                path=f"$.agents[{index}]",
                schema_version=(
                    RUNNER_SCHEMA_VERSION_V54
                    if wire_schema_version
                    in {
                        RUNNER_SCHEMA_VERSION_V54,
                        RUNNER_SCHEMA_VERSION_V55,
                        RUNNER_SCHEMA_VERSION_V56,
                        RUNNER_SCHEMA_VERSION_V57,
                        RUNNER_SCHEMA_VERSION_V58,
                        RUNNER_SCHEMA_VERSION_V59,
                        RUNNER_SCHEMA_VERSION_V60,
                        RUNNER_SCHEMA_VERSION_V61,
                        RUNNER_SCHEMA_VERSION_V62,
                        RUNNER_SCHEMA_VERSION_V63,
                    }
                    else (
                        RUNNER_SCHEMA_VERSION_V53
                        if wire_schema_version == RUNNER_SCHEMA_VERSION_V53
                        else (
                            RUNNER_SCHEMA_VERSION_V52
                            if wire_schema_version == RUNNER_SCHEMA_VERSION_V52
                            else (
                                RUNNER_SCHEMA_VERSION_V46
                                if wire_schema_version == RUNNER_SCHEMA_VERSION_V46
                                else (
                                    RUNNER_SCHEMA_VERSION_V51
                                    if wire_schema_version == RUNNER_SCHEMA_VERSION_V51
                                    else (
                                        RUNNER_SCHEMA_VERSION_V50
                                        if wire_schema_version
                                        == RUNNER_SCHEMA_VERSION_V50
                                        else (
                                            RUNNER_SCHEMA_VERSION_V49
                                            if wire_schema_version
                                            == RUNNER_SCHEMA_VERSION_V49
                                            else (
                                                RUNNER_SCHEMA_VERSION_V47
                                                if wire_schema_version
                                                in {
                                                    RUNNER_SCHEMA_VERSION_V47,
                                                    RUNNER_SCHEMA_VERSION_V48,
                                                }
                                                else schema_version
                                            )
                                        )
                                    )
                                )
                            )
                        )
                    )
                ),
            )
        )
    cadence = checkpoint_raw["cadence_ticks"]
    if cadence is not None and (
        isinstance(cadence, bool) or not isinstance(cadence, int) or cadence < 0
    ):
        raise RunnerSerializationError(
            "invalid_int", "$.persistence.checkpoint.cadence_ticks"
        )
    try:
        return SimulationRunnerConfig(
            seed=_nonneg_int_field(data, "seed", path="$"),
            stochastic_identity=StochasticIdentity(
                _str_field(data, "stochastic_identity", path="$")
            ),
            scenario=_decode_scenario(scenario_raw, path="$.scenario"),
            agents=tuple(agents_list),
            stop_policy=RunnerStopPolicy(
                max_ticks=_nonneg_int_field(
                    stop_raw, "max_ticks", path="$.stop_policy"
                ),
                stop_on_all_agents_terminal=_bool_field(
                    stop_raw, "stop_on_all_agents_terminal", path="$.stop_policy"
                ),
                allow_injected_stop=_bool_field(
                    stop_raw, "allow_injected_stop", path="$.stop_policy"
                ),
                allow_cancellation=_bool_field(
                    stop_raw, "allow_cancellation", path="$.stop_policy"
                ),
            ),
            mortality_mode=MortalityMode(_str_field(data, "mortality_mode", path="$")),
            cognition_failure_policy=CognitionFailurePolicy(
                _str_field(data, "cognition_failure_policy", path="$")
            ),
            provider=_decode_provider(provider_raw, path="$.provider"),
            persistence=RunnerPersistenceSpec(
                durable=_bool_field(persistence_raw, "durable", path="$.persistence"),
                checkpoint=RunnerCheckpointPolicy(
                    enabled=_bool_field(
                        checkpoint_raw, "enabled", path="$.persistence.checkpoint"
                    ),
                    cadence_ticks=cadence,
                ),
            ),
            experiment=experiment,
            capability_flags=capability_flags,
            v3_capability_flags=v3_capability_flags,
            v4_capability_flags=v4_capability_flags,
            measurement_instruments=measurement_instruments,
            disease_mechanics=disease_mechanics,
            medical_beliefs=medical_beliefs,
            ecological_resources=ecological_resources,
            overexploitation=overexploitation,
            commons_governance=commons_governance,
            disasters=disasters,
            cognition_trace=cognition_trace,
            schema_version=_str_field(data, "schema_version", path="$"),
            derivation_version=_str_field(data, "derivation_version", path="$"),
            mortality_policy_version=_str_field(
                data, "mortality_policy_version", path="$"
            ),
            environmental_dynamics=(
                _decode_environmental_dynamics(data["environmental_dynamics"])
                if schema_version == RUNNER_SCHEMA_VERSION_V14
                or (
                    schema_version
                    in {
                        RUNNER_SCHEMA_VERSION_V15,
                        RUNNER_SCHEMA_VERSION_V16,
                        RUNNER_SCHEMA_VERSION_V17,
                        RUNNER_SCHEMA_VERSION_V18,
                        RUNNER_SCHEMA_VERSION_V19,
                        RUNNER_SCHEMA_VERSION_V20,
                        RUNNER_SCHEMA_VERSION_V21,
                        RUNNER_SCHEMA_VERSION_V22,
                        RUNNER_SCHEMA_VERSION_V23,
                        RUNNER_SCHEMA_VERSION_V24,
                        RUNNER_SCHEMA_VERSION_V25,
                        RUNNER_SCHEMA_VERSION_V26,
                        RUNNER_SCHEMA_VERSION_V27,
                        RUNNER_SCHEMA_VERSION_V28,
                        RUNNER_SCHEMA_VERSION_V29,
                        RUNNER_SCHEMA_VERSION_V30,
                        RUNNER_SCHEMA_VERSION_V31,
                        RUNNER_SCHEMA_VERSION_V32,
                        RUNNER_SCHEMA_VERSION_V33,
                        RUNNER_SCHEMA_VERSION_V34,
                        RUNNER_SCHEMA_VERSION_V35,
                        RUNNER_SCHEMA_VERSION_V36,
                        RUNNER_SCHEMA_VERSION_V37,
                        RUNNER_SCHEMA_VERSION_V38,
                        RUNNER_SCHEMA_VERSION_V39,
                        RUNNER_SCHEMA_VERSION_V40,
                        RUNNER_SCHEMA_VERSION_V41,
                        RUNNER_SCHEMA_VERSION_V42,
                        RUNNER_SCHEMA_VERSION_V43,
                        RUNNER_SCHEMA_VERSION_V44,
                        RUNNER_SCHEMA_VERSION_V45,
                        RUNNER_SCHEMA_VERSION_V46,
                        RUNNER_SCHEMA_VERSION_V47,
                        RUNNER_SCHEMA_VERSION_V48,
                        RUNNER_SCHEMA_VERSION_V49,
                        RUNNER_SCHEMA_VERSION_V50,
                        RUNNER_SCHEMA_VERSION_V51,
                        RUNNER_SCHEMA_VERSION_V52,
                        RUNNER_SCHEMA_VERSION_V53,
                        RUNNER_SCHEMA_VERSION_V54,
                        RUNNER_SCHEMA_VERSION_V55,
                        RUNNER_SCHEMA_VERSION_V56,
                        RUNNER_SCHEMA_VERSION_V57,
                        RUNNER_SCHEMA_VERSION_V58,
                        RUNNER_SCHEMA_VERSION_V59,
                        RUNNER_SCHEMA_VERSION_V60,
                        RUNNER_SCHEMA_VERSION_V61,
                        RUNNER_SCHEMA_VERSION_V62,
                        RUNNER_SCHEMA_VERSION_V63,
                    }
                    and "environmental_dynamics" in data
                )
                else None
            ),
            population_lifecycle=population_lifecycle,
            new_agent_initialization=new_agent_initialization,
            kinship=kinship,
            dependency_care=dependency_care,
            developmental_learning=developmental_learning,
            mentorship=mentorship,
            cultural_feature_provenance=cultural_feature_provenance,
            historical_memory_layers=historical_memory_layers,
            generational_narratives=generational_narratives,
            generational_run=generational_run,
            durable_records=durable_records,
            knowledge_repositories=knowledge_repositories,
            knowledge_genealogy=knowledge_genealogy,
            bounded_experimentation=(
                _decode_bounded_experimentation(
                    data["bounded_experimentation"],
                    path="$.bounded_experimentation",
                )
                if schema_version == RUNNER_SCHEMA_VERSION_V36
                or (
                    schema_version
                    in {
                        RUNNER_SCHEMA_VERSION_V37,
                        RUNNER_SCHEMA_VERSION_V38,
                        RUNNER_SCHEMA_VERSION_V39,
                        RUNNER_SCHEMA_VERSION_V40,
                        RUNNER_SCHEMA_VERSION_V41,
                        RUNNER_SCHEMA_VERSION_V42,
                        RUNNER_SCHEMA_VERSION_V43,
                        RUNNER_SCHEMA_VERSION_V44,
                        RUNNER_SCHEMA_VERSION_V45,
                        RUNNER_SCHEMA_VERSION_V46,
                        RUNNER_SCHEMA_VERSION_V47,
                        RUNNER_SCHEMA_VERSION_V48,
                        RUNNER_SCHEMA_VERSION_V49,
                        RUNNER_SCHEMA_VERSION_V50,
                        RUNNER_SCHEMA_VERSION_V51,
                        RUNNER_SCHEMA_VERSION_V52,
                        RUNNER_SCHEMA_VERSION_V53,
                        RUNNER_SCHEMA_VERSION_V54,
                        RUNNER_SCHEMA_VERSION_V55,
                        RUNNER_SCHEMA_VERSION_V56,
                        RUNNER_SCHEMA_VERSION_V57,
                        RUNNER_SCHEMA_VERSION_V58,
                        RUNNER_SCHEMA_VERSION_V59,
                        RUNNER_SCHEMA_VERSION_V60,
                        RUNNER_SCHEMA_VERSION_V61,
                        RUNNER_SCHEMA_VERSION_V62,
                        RUNNER_SCHEMA_VERSION_V63,
                    }
                    and "bounded_experimentation" in data
                )
                else None
            ),
            technique_lifecycle=(
                _decode_technique_lifecycle(
                    data["technique_lifecycle"],
                    path="$.technique_lifecycle",
                )
                if schema_version == RUNNER_SCHEMA_VERSION_V37
                or (
                    schema_version
                    in {
                        RUNNER_SCHEMA_VERSION_V38,
                        RUNNER_SCHEMA_VERSION_V39,
                        RUNNER_SCHEMA_VERSION_V40,
                        RUNNER_SCHEMA_VERSION_V41,
                        RUNNER_SCHEMA_VERSION_V42,
                        RUNNER_SCHEMA_VERSION_V43,
                        RUNNER_SCHEMA_VERSION_V44,
                        RUNNER_SCHEMA_VERSION_V45,
                        RUNNER_SCHEMA_VERSION_V46,
                        RUNNER_SCHEMA_VERSION_V47,
                        RUNNER_SCHEMA_VERSION_V48,
                        RUNNER_SCHEMA_VERSION_V49,
                        RUNNER_SCHEMA_VERSION_V50,
                        RUNNER_SCHEMA_VERSION_V51,
                        RUNNER_SCHEMA_VERSION_V52,
                        RUNNER_SCHEMA_VERSION_V53,
                        RUNNER_SCHEMA_VERSION_V54,
                        RUNNER_SCHEMA_VERSION_V55,
                        RUNNER_SCHEMA_VERSION_V56,
                        RUNNER_SCHEMA_VERSION_V57,
                        RUNNER_SCHEMA_VERSION_V58,
                        RUNNER_SCHEMA_VERSION_V59,
                        RUNNER_SCHEMA_VERSION_V60,
                        RUNNER_SCHEMA_VERSION_V61,
                        RUNNER_SCHEMA_VERSION_V62,
                        RUNNER_SCHEMA_VERSION_V63,
                    }
                    and "technique_lifecycle" in data
                )
                else None
            ),
            possession_succession=(
                _decode_possession_succession(
                    data["possession_succession"],
                    path="$.possession_succession",
                )
                if schema_version == RUNNER_SCHEMA_VERSION_V38
                or (
                    schema_version
                    in {
                        RUNNER_SCHEMA_VERSION_V39,
                        RUNNER_SCHEMA_VERSION_V40,
                        RUNNER_SCHEMA_VERSION_V41,
                        RUNNER_SCHEMA_VERSION_V42,
                        RUNNER_SCHEMA_VERSION_V43,
                        RUNNER_SCHEMA_VERSION_V44,
                        RUNNER_SCHEMA_VERSION_V45,
                        RUNNER_SCHEMA_VERSION_V46,
                        RUNNER_SCHEMA_VERSION_V47,
                        RUNNER_SCHEMA_VERSION_V48,
                        RUNNER_SCHEMA_VERSION_V49,
                        RUNNER_SCHEMA_VERSION_V50,
                        RUNNER_SCHEMA_VERSION_V51,
                        RUNNER_SCHEMA_VERSION_V52,
                        RUNNER_SCHEMA_VERSION_V53,
                        RUNNER_SCHEMA_VERSION_V54,
                        RUNNER_SCHEMA_VERSION_V55,
                        RUNNER_SCHEMA_VERSION_V56,
                        RUNNER_SCHEMA_VERSION_V57,
                        RUNNER_SCHEMA_VERSION_V58,
                        RUNNER_SCHEMA_VERSION_V59,
                        RUNNER_SCHEMA_VERSION_V60,
                        RUNNER_SCHEMA_VERSION_V61,
                        RUNNER_SCHEMA_VERSION_V62,
                        RUNNER_SCHEMA_VERSION_V63,
                    }
                    and "possession_succession" in data
                )
                else None
            ),
            structured_commitments=(
                _decode_structured_commitments(
                    data["structured_commitments"],
                    path="$.structured_commitments",
                )
                if schema_version == RUNNER_SCHEMA_VERSION_V39
                or (
                    schema_version
                    in {
                        RUNNER_SCHEMA_VERSION_V40,
                        RUNNER_SCHEMA_VERSION_V41,
                        RUNNER_SCHEMA_VERSION_V42,
                        RUNNER_SCHEMA_VERSION_V43,
                        RUNNER_SCHEMA_VERSION_V44,
                        RUNNER_SCHEMA_VERSION_V45,
                        RUNNER_SCHEMA_VERSION_V46,
                        RUNNER_SCHEMA_VERSION_V47,
                        RUNNER_SCHEMA_VERSION_V48,
                        RUNNER_SCHEMA_VERSION_V49,
                        RUNNER_SCHEMA_VERSION_V50,
                        RUNNER_SCHEMA_VERSION_V51,
                        RUNNER_SCHEMA_VERSION_V52,
                        RUNNER_SCHEMA_VERSION_V53,
                        RUNNER_SCHEMA_VERSION_V54,
                        RUNNER_SCHEMA_VERSION_V55,
                        RUNNER_SCHEMA_VERSION_V56,
                        RUNNER_SCHEMA_VERSION_V57,
                        RUNNER_SCHEMA_VERSION_V58,
                        RUNNER_SCHEMA_VERSION_V59,
                        RUNNER_SCHEMA_VERSION_V60,
                        RUNNER_SCHEMA_VERSION_V61,
                        RUNNER_SCHEMA_VERSION_V62,
                        RUNNER_SCHEMA_VERSION_V63,
                    }
                    and "structured_commitments" in data
                )
                else None
            ),
            subjective_valuation=(
                _decode_subjective_valuation(
                    data["subjective_valuation"],
                    path="$.subjective_valuation",
                )
                if schema_version
                in {RUNNER_SCHEMA_VERSION_V40, RUNNER_SCHEMA_VERSION_V41}
                or (
                    schema_version
                    in {RUNNER_SCHEMA_VERSION_V42, RUNNER_SCHEMA_VERSION_V43}
                    and "subjective_valuation" in data
                )
                else None
            ),
            resource_exchange_profile=(
                _decode_resource_exchange_profile(
                    data["resource_exchange_profile"],
                    path="$.resource_exchange_profile",
                )
                if schema_version == RUNNER_SCHEMA_VERSION_V41
                or (
                    schema_version
                    in {RUNNER_SCHEMA_VERSION_V42, RUNNER_SCHEMA_VERSION_V43}
                    and "resource_exchange_profile" in data
                )
                else None
            ),
            collective_projects=(
                _decode_collective_projects(
                    data["collective_projects"],
                    path="$.collective_projects",
                )
                if schema_version
                in {
                    RUNNER_SCHEMA_VERSION_V42,
                    RUNNER_SCHEMA_VERSION_V43,
                    RUNNER_SCHEMA_VERSION_V44,
                    RUNNER_SCHEMA_VERSION_V45,
                    RUNNER_SCHEMA_VERSION_V46,
                    RUNNER_SCHEMA_VERSION_V47,
                    RUNNER_SCHEMA_VERSION_V48,
                    RUNNER_SCHEMA_VERSION_V49,
                    RUNNER_SCHEMA_VERSION_V50,
                    RUNNER_SCHEMA_VERSION_V51,
                    RUNNER_SCHEMA_VERSION_V52,
                    RUNNER_SCHEMA_VERSION_V53,
                    RUNNER_SCHEMA_VERSION_V54,
                    RUNNER_SCHEMA_VERSION_V55,
                    RUNNER_SCHEMA_VERSION_V56,
                    RUNNER_SCHEMA_VERSION_V57,
                    RUNNER_SCHEMA_VERSION_V58,
                    RUNNER_SCHEMA_VERSION_V59,
                    RUNNER_SCHEMA_VERSION_V60,
                    RUNNER_SCHEMA_VERSION_V61,
                    RUNNER_SCHEMA_VERSION_V62,
                    RUNNER_SCHEMA_VERSION_V63,
                }
                and "collective_projects" in data
                else None
            ),
            public_goods=(
                _decode_public_goods(
                    data["public_goods"],
                    path="$.public_goods",
                )
                if schema_version
                in {
                    RUNNER_SCHEMA_VERSION_V43,
                    RUNNER_SCHEMA_VERSION_V44,
                    RUNNER_SCHEMA_VERSION_V45,
                    RUNNER_SCHEMA_VERSION_V46,
                    RUNNER_SCHEMA_VERSION_V47,
                    RUNNER_SCHEMA_VERSION_V48,
                    RUNNER_SCHEMA_VERSION_V49,
                    RUNNER_SCHEMA_VERSION_V50,
                    RUNNER_SCHEMA_VERSION_V51,
                    RUNNER_SCHEMA_VERSION_V52,
                    RUNNER_SCHEMA_VERSION_V53,
                    RUNNER_SCHEMA_VERSION_V54,
                    RUNNER_SCHEMA_VERSION_V55,
                    RUNNER_SCHEMA_VERSION_V56,
                    RUNNER_SCHEMA_VERSION_V57,
                    RUNNER_SCHEMA_VERSION_V58,
                    RUNNER_SCHEMA_VERSION_V59,
                    RUNNER_SCHEMA_VERSION_V60,
                    RUNNER_SCHEMA_VERSION_V61,
                    RUNNER_SCHEMA_VERSION_V62,
                    RUNNER_SCHEMA_VERSION_V63,
                }
                and "public_goods" in data
                else None
            ),
            regions_migration=(
                _decode_regions_migration(
                    data["regions_migration"], path="$.regions_migration"
                )
                if wire_schema_version
                in {
                    RUNNER_SCHEMA_VERSION_V44,
                    RUNNER_SCHEMA_VERSION_V45,
                    RUNNER_SCHEMA_VERSION_V46,
                    RUNNER_SCHEMA_VERSION_V47,
                    RUNNER_SCHEMA_VERSION_V48,
                    RUNNER_SCHEMA_VERSION_V49,
                    RUNNER_SCHEMA_VERSION_V50,
                    RUNNER_SCHEMA_VERSION_V51,
                    RUNNER_SCHEMA_VERSION_V52,
                    RUNNER_SCHEMA_VERSION_V53,
                    RUNNER_SCHEMA_VERSION_V54,
                    RUNNER_SCHEMA_VERSION_V55,
                    RUNNER_SCHEMA_VERSION_V56,
                    RUNNER_SCHEMA_VERSION_V57,
                    RUNNER_SCHEMA_VERSION_V58,
                    RUNNER_SCHEMA_VERSION_V59,
                    RUNNER_SCHEMA_VERSION_V60,
                    RUNNER_SCHEMA_VERSION_V61,
                    RUNNER_SCHEMA_VERSION_V62,
                    RUNNER_SCHEMA_VERSION_V63,
                }
                and "regions_migration" in data
                else None
            ),
            cultural_contact=(
                _decode_cultural_contact(
                    data["cultural_contact"], path="$.cultural_contact"
                )
                if wire_schema_version
                in {
                    RUNNER_SCHEMA_VERSION_V45,
                    RUNNER_SCHEMA_VERSION_V46,
                    RUNNER_SCHEMA_VERSION_V47,
                    RUNNER_SCHEMA_VERSION_V48,
                    RUNNER_SCHEMA_VERSION_V49,
                    RUNNER_SCHEMA_VERSION_V50,
                    RUNNER_SCHEMA_VERSION_V51,
                    RUNNER_SCHEMA_VERSION_V52,
                    RUNNER_SCHEMA_VERSION_V53,
                    RUNNER_SCHEMA_VERSION_V54,
                    RUNNER_SCHEMA_VERSION_V55,
                    RUNNER_SCHEMA_VERSION_V56,
                    RUNNER_SCHEMA_VERSION_V57,
                    RUNNER_SCHEMA_VERSION_V58,
                    RUNNER_SCHEMA_VERSION_V59,
                    RUNNER_SCHEMA_VERSION_V60,
                    RUNNER_SCHEMA_VERSION_V61,
                    RUNNER_SCHEMA_VERSION_V62,
                    RUNNER_SCHEMA_VERSION_V63,
                }
                and "cultural_contact" in data
                else None
            ),
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", "$") from exc


def runner_config_fingerprint(config: SimulationRunnerConfig) -> str:
    return _sha256_hex(encode_runner_config(config))


def scenario_fingerprint(config: SimulationRunnerConfig) -> str:
    document = {
        "derivation_version": config.derivation_version,
        "scenario": _encode_scenario(config.scenario),
        "seed": config.seed,
        "stochastic_identity": config.stochastic_identity.value,
    }
    return _sha256_hex(_canonical_dumps(document))


def cognition_fingerprint(config: SimulationRunnerConfig) -> str:
    document: dict[str, object] = {
        "agents": [
            {
                "agent_id": agent.agent_id.value,
                "cognition": _encode_cognition(
                    agent.cognition, schema_version=config.schema_version
                ),
            }
            for agent in config.agents
        ],
        "mortality_mode": config.mortality_mode.value,
        "mortality_policy_version": config.mortality_policy_version,
        "policy_version": COGNITION_POLICY_VERSION,
    }
    if config.medical_beliefs is not None:
        document["medical_beliefs"] = encode_medical_beliefs(
            config.medical_beliefs
        )
    if config.cognitive_lod is not None:
        document["cognitive_lod"] = _encode_cognitive_lod(config.cognitive_lod)
    if config.event_driven_cognition is not None:
        document["event_driven_cognition"] = {
            "schema_version": RUNNER_SCHEMA_VERSION_V65,
            **_encode_event_driven(config.event_driven_cognition),
        }
    if config.routine_policy is not None:
        document["routine_policy"] = {
            "schema_version": RUNNER_SCHEMA_VERSION_V66,
            **_encode_routine_policy(config.routine_policy),
        }
    if config.hierarchical_scheduler is not None:
        document["hierarchical_scheduler"] = _encode_hierarchical_scheduler(
            config.hierarchical_scheduler
        )
    return _sha256_hex(_canonical_dumps(document))


def scheduler_schedule_fingerprint(config: SimulationRunnerConfig) -> str:
    """Bind the canonical scheduler, wake policy, and optional treatments.

    The digest deliberately excludes run identity and every objective or
    subjective fact. The containing journal commit carries run identity.
    """

    if type(config) is not SimulationRunnerConfig:
        raise TypeError(
            "scheduler_schedule_fingerprint requires SimulationRunnerConfig"
        )
    spec = config.hierarchical_scheduler
    if spec is None:
        raise ValueError(
            "scheduler fingerprint requires hierarchical_scheduler "
            "(code=hierarchical_scheduler_missing)"
        )
    wake = config.event_driven_cognition
    if wake is None:
        raise ValueError(
            "scheduler fingerprint requires event_driven_cognition "
            "(code=hierarchical_scheduler_requires_wake_policy)"
        )
    document: dict[str, object] = {
        "hierarchical_scheduler": _encode_hierarchical_scheduler(spec),
        "event_driven_cognition": _encode_event_driven(wake),
    }
    if config.cognitive_lod is not None:
        document["cognitive_lod"] = _encode_cognitive_lod(config.cognitive_lod)
    if config.routine_policy is not None:
        document["routine_policy"] = _encode_routine_policy(config.routine_policy)
    return _sha256_hex(_canonical_dumps(document))


def provider_fingerprint(config: SimulationRunnerConfig) -> str:
    document: dict[str, object] = {
        "provider": _encode_provider(config.provider),
        "settings_version": PROVIDER_SETTINGS_VERSION,
    }
    if config.model_routing is not None:
        document["model_routing"] = _encode_model_routing(config.model_routing)
    return _sha256_hex(_canonical_dumps(document))


def build_runner_diagnostics(
    config: SimulationRunnerConfig,
) -> RunnerConfigDiagnostics:
    """Convenience wrapper used by contracts logging helpers."""
    return runner_config_diagnostics(
        config,
        config_fingerprint=runner_config_fingerprint(config),
        scenario_fingerprint=scenario_fingerprint(config),
        cognition_fingerprint=cognition_fingerprint(config),
        provider_fingerprint=provider_fingerprint(config),
    )


def encode_runner_result_document(document: object) -> bytes:
    """Encode a result document as strict canonical JSON bytes."""
    if type(document) is not SimulationRunnerResultDocument:
        raise TypeError(
            "encode_runner_result_document requires SimulationRunnerResultDocument"
        )
    payload: dict[str, Any] = {
        "attempt_count": document.attempt_count,
        "cognition_fingerprint": document.cognition_fingerprint,
        "config_fingerprint": document.config_fingerprint,
        "exact_trajectory_hash": document.exact_trajectory_hash,
        "replica_normalized_trajectory_hash": (
            document.replica_normalized_trajectory_hash
        ),
        "run_id": document.run_id,
        "scenario_fingerprint": document.scenario_fingerprint,
        "schema_version": document.schema_version,
        "stop_reason": document.stop_reason,
        "ticks_committed": document.ticks_committed,
    }
    if document.schema_version in {
        RESULT_SCHEMA_VERSION_V2,
        RESULT_SCHEMA_VERSION_V3,
    }:
        payload["cognition_invocations"] = document.cognition_invocations
        payload["finalized_tick_count"] = document.finalized_tick_count
        payload["goal_transition_count"] = document.goal_transition_count
        payload["imagination_evaluations"] = document.imagination_evaluations
        payload["imagined_future_count"] = document.imagined_future_count
        payload["objective_state_hash"] = document.objective_state_hash
    if document.schema_version == RESULT_SCHEMA_VERSION_V3:
        if document.generational_progress is None or document.stop_evidence is None:
            raise ValueError(
                "runner-result-v3 requires generational_progress and stop_evidence"
            )
        payload["generational_progress"] = encode_population_progress(
            document.generational_progress
        )
        payload["stop_evidence"] = encode_stop_evidence(document.stop_evidence)
    return _canonical_dumps(payload)


def decode_runner_result_document(payload: bytes) -> SimulationRunnerResultDocument:
    """Decode a strict canonical runner result document."""
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("decode_runner_result_document requires bytes")
    try:
        decoder = json.JSONDecoder(object_pairs_hook=_reject_duplicate_keys)
        data = decoder.decode(bytes(payload).decode("utf-8"))
    except RunnerSerializationError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RunnerSerializationError("invalid_json", "$") from exc
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_object", "$")
    schema_version = _str_field(data, "schema_version", path="$")
    if schema_version not in SUPPORTED_RESULT_SCHEMA_VERSIONS:
        raise RunnerSerializationError("unsupported_version", "$.schema_version")
    base_keys = {
        "attempt_count",
        "cognition_fingerprint",
        "config_fingerprint",
        "exact_trajectory_hash",
        "replica_normalized_trajectory_hash",
        "run_id",
        "scenario_fingerprint",
        "schema_version",
        "stop_reason",
        "ticks_committed",
    }
    v2_keys = {
        "cognition_invocations",
        "finalized_tick_count",
        "goal_transition_count",
        "imagination_evaluations",
        "imagined_future_count",
        "objective_state_hash",
    }
    if schema_version == RESULT_SCHEMA_VERSION_V1:
        _require_keys(data, base_keys, path="$")
    elif schema_version == RESULT_SCHEMA_VERSION_V2:
        _require_keys(data, base_keys | v2_keys, path="$")
    else:
        _require_keys(
            data,
            base_keys | v2_keys | {"generational_progress", "stop_evidence"},
            path="$",
        )
    progress = (
        decode_population_progress(
            data["generational_progress"], path="$.generational_progress"
        )
        if schema_version == RESULT_SCHEMA_VERSION_V3
        else None
    )
    evidence = (
        decode_stop_evidence(data["stop_evidence"], path="$.stop_evidence")
        if schema_version == RESULT_SCHEMA_VERSION_V3
        else None
    )
    objective_hash = data.get("objective_state_hash")
    if objective_hash is not None and type(objective_hash) is not str:
        raise RunnerSerializationError("invalid_string", "$.objective_state_hash")
    try:
        return SimulationRunnerResultDocument(
            schema_version=schema_version,
            run_id=_str_field(data, "run_id", path="$"),
            stop_reason=_str_field(data, "stop_reason", path="$"),
            ticks_committed=_nonneg_int_field(data, "ticks_committed", path="$"),
            config_fingerprint=_str_field(data, "config_fingerprint", path="$"),
            scenario_fingerprint=_str_field(data, "scenario_fingerprint", path="$"),
            cognition_fingerprint=_str_field(data, "cognition_fingerprint", path="$"),
            exact_trajectory_hash=_str_field(data, "exact_trajectory_hash", path="$"),
            replica_normalized_trajectory_hash=_str_field(
                data, "replica_normalized_trajectory_hash", path="$"
            ),
            attempt_count=_nonneg_int_field(data, "attempt_count", path="$"),
            objective_state_hash=objective_hash,
            cognition_invocations=(
                _nonneg_int_field(data, "cognition_invocations", path="$")
                if schema_version != RESULT_SCHEMA_VERSION_V1
                else 0
            ),
            imagination_evaluations=(
                _nonneg_int_field(data, "imagination_evaluations", path="$")
                if schema_version != RESULT_SCHEMA_VERSION_V1
                else 0
            ),
            imagined_future_count=(
                _nonneg_int_field(data, "imagined_future_count", path="$")
                if schema_version != RESULT_SCHEMA_VERSION_V1
                else 0
            ),
            goal_transition_count=(
                _nonneg_int_field(data, "goal_transition_count", path="$")
                if schema_version != RESULT_SCHEMA_VERSION_V1
                else 0
            ),
            finalized_tick_count=(
                _nonneg_int_field(data, "finalized_tick_count", path="$")
                if schema_version != RESULT_SCHEMA_VERSION_V1
                else 0
            ),
            generational_progress=progress,
            stop_evidence=evidence,
        )
    except RunnerSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise RunnerSerializationError("invalid_model", "$") from exc


def runner_result_fingerprint(document: object) -> str:
    return _sha256_hex(encode_runner_result_document(document))


def _encode_resolution_evidence(
    evidence: object, *, include_request_id: bool
) -> dict[str, Any]:
    from simulation.runner_models import ActionResolutionEvidence

    if type(evidence) is not ActionResolutionEvidence:
        raise TypeError("evidence must be ActionResolutionEvidence")
    payload: dict[str, Any] = {
        "agent_id": evidence.agent_id.value,
        "base_revision": evidence.base_revision,
        "command_kind": evidence.command_kind,
        "ordinal": evidence.ordinal,
        "reason": evidence.reason.value,
        "resulting_revision": evidence.resulting_revision,
        "status": evidence.status.value,
        "tick": evidence.tick,
    }
    if include_request_id:
        payload["request_id"] = evidence.request_id
    return payload


def _encode_tick_receipt_for_hash(
    receipt: FinalizedTickReceipt, *, include_run_scoped_ids: bool
) -> dict[str, Any]:
    return {
        "base_revision": receipt.base_revision,
        "event_count": receipt.event_count,
        "objective_state_hash": receipt.objective_state_hash,
        "resolutions": [
            _encode_resolution_evidence(item, include_request_id=include_run_scoped_ids)
            for item in receipt.resolutions
        ],
        "resulting_revision": receipt.resulting_revision,
        "resulting_tick": receipt.resulting_tick,
        "tick": receipt.tick,
    }


def _iter_trajectory_hash_bytes(
    *,
    mode: str,
    run_id: str | None,
    tick_receipts: tuple[FinalizedTickReceipt, ...],
    include_run_scoped_ids: bool,
) -> Iterator[bytes]:
    """Yield byte-equivalent canonical trajectory JSON without a full list."""
    header: dict[str, object] = {"mode": mode}
    if run_id is not None:
        header["run_id"] = run_id
    encoded_header = _canonical_dumps(header)
    yield encoded_header[:-1] + b',"ticks":['
    first = True
    for receipt in tick_receipts:
        if not first:
            yield b","
        first = False
        yield _canonical_dumps(
            _encode_tick_receipt_for_hash(
                receipt, include_run_scoped_ids=include_run_scoped_ids
            )
        )
    yield b"]}"


def _sha256_stream(chunks: Iterable[bytes]) -> str:
    hasher = hashlib.sha256()
    for chunk in chunks:
        hasher.update(chunk)
    return hasher.hexdigest()


def exact_trajectory_hash(
    *,
    run_id: str,
    tick_receipts: tuple[FinalizedTickReceipt, ...],
) -> str:
    """Hash trajectory identity including run-scoped identifiers."""
    return _sha256_stream(
        _iter_trajectory_hash_bytes(
            mode="exact",
            run_id=run_id,
            tick_receipts=tick_receipts,
            include_run_scoped_ids=True,
        )
    )


def replica_normalized_trajectory_hash(
    *,
    tick_receipts: tuple[FinalizedTickReceipt, ...],
) -> str:
    """Hash trajectory identity with documented run-derived IDs removed.

    Strips ``request_id`` (run-derived) and omits ``run_id``. Tick ordinals,
    agent identities, command kinds, statuses, and revisions remain so distinct
    trajectories cannot collapse.
    """
    return _sha256_stream(
        _iter_trajectory_hash_bytes(
            mode="replica",
            run_id=None,
            tick_receipts=tick_receipts,
            include_run_scoped_ids=False,
        )
    )


def objective_projection_hash(projection: object) -> str:
    """Canonical hash of a detached objective projection."""
    from simulation.runner_models import DetachedObjectiveProjection

    if type(projection) is not DetachedObjectiveProjection:
        raise TypeError("projection must be DetachedObjectiveProjection")
    document = {
        "bodies": [
            {
                "entity_id": body.entity_id.value,
                "inventory": [item.value for item in body.inventory],
                "life_status": body.life_status.value,
                "location_id": body.location_id.value,
            }
            for body in projection.bodies
        ],
        "projection_version": projection.projection_version,
        "revision": projection.revision,
        "tick": projection.tick,
    }
    return _sha256_hex(_canonical_dumps(document))


def build_runner_result_document(
    *,
    result: object,
    config: SimulationRunnerConfig,
) -> SimulationRunnerResultDocument:
    """Build a versioned result document from a finalized runner result."""
    if type(result) is not SimulationRunnerResult:
        raise TypeError("result must be SimulationRunnerResult")
    tick_receipts = result.finalized_tick_receipts
    if tick_receipts:
        exact = exact_trajectory_hash(
            run_id=result.run_id.value, tick_receipts=tick_receipts
        )
        replica = replica_normalized_trajectory_hash(tick_receipts=tick_receipts)
    else:
        # Legacy/empty evidence path: preserve run-scoped vs replica distinction.
        exact = _sha256_hex(
            f"exact|{result.run_id.value}|{result.ticks_committed}".encode()
        )
        replica = _sha256_hex(
            (
                f"replica|{config.stochastic_identity.value}|{result.ticks_committed}"
            ).encode()
        )
    counters = result.cognition_counters
    if type(counters) is not CognitionCounters:
        counters = CognitionCounters()
    generational = config.generational_run is not None
    if generational:
        if result.generational_progress is None or result.stop_evidence is None:
            raise ValueError(
                "generational result requires progress and stop evidence "
                "(code=generational_result_inconsistent)"
            )
        result_schema_version = RESULT_SCHEMA_VERSION_V3
    else:
        if result.generational_progress is not None or result.stop_evidence is not None:
            raise ValueError(
                "legacy result forbids generational fields "
                "(code=generational_result_inconsistent)"
            )
        result_schema_version = RESULT_SCHEMA_VERSION
    return SimulationRunnerResultDocument(
        schema_version=result_schema_version,
        run_id=result.run_id.value,
        stop_reason=result.stop_reason.value,
        ticks_committed=result.ticks_committed,
        config_fingerprint=runner_config_fingerprint(config),
        scenario_fingerprint=scenario_fingerprint(config),
        cognition_fingerprint=cognition_fingerprint(config),
        exact_trajectory_hash=exact,
        replica_normalized_trajectory_hash=replica,
        attempt_count=len(result.attempt_receipts),
        objective_state_hash=result.objective_state_hash,
        cognition_invocations=counters.cognition_invocations,
        imagination_evaluations=counters.imagination_evaluations,
        imagined_future_count=counters.imagined_future_count,
        goal_transition_count=len(result.goal_transition_receipts),
        finalized_tick_count=len(tick_receipts),
        generational_progress=result.generational_progress,
        stop_evidence=result.stop_evidence,
    )


def finalization_command_to_mapping(command: object) -> dict[str, Any]:
    """Encode a FinalizationCommand to a JSONB-safe mapping (log-free)."""
    from agents.cognition.models import IntentionCode, InternalAgentState
    from memory.models import Belief
    from simulation.agent_runtime import AgentRuntimeStatus
    from simulation.clock import Tick
    from simulation.lifecycle import ActionSubmission, TickToken
    from simulation.models import RunId
    from simulation.replication_checkpoint import (
        encode_replication_state,
        encode_scientific_experiment_state,
    )
    from simulation.run_control import (
        FINALIZATION_COMMAND_ACCEPTED_VERSIONS,
        FINALIZATION_COMMAND_CODEC_VERSION_V2,
        FINALIZATION_COMMAND_CODEC_VERSION_V3,
        FINALIZATION_COMMAND_CODEC_VERSION_V4,
        FINALIZATION_COMMAND_CODEC_VERSION_V5,
        FINALIZATION_COMMAND_CODEC_VERSION_V6,
        FINALIZATION_COMMAND_CODEC_VERSION_V7,
        FinalizationCommand,
    )
    from simulation.serialization import encode_domain
    from simulation.subjective_serialization import encode_subjective_mutation_batch

    if type(command) is not FinalizationCommand:
        raise TypeError("finalization_command_to_mapping requires FinalizationCommand")
    if command.codec_version not in FINALIZATION_COMMAND_ACCEPTED_VERSIONS:
        raise RunnerSerializationError("unsupported_codec_version", "$.codec_version")
    state = command.next_internal_state
    if type(state) is not InternalAgentState:
        raise RunnerSerializationError(
            "invalid_internal_state", "$.next_internal_state"
        )
    submission = command.submission
    if type(submission) is not ActionSubmission:
        raise RunnerSerializationError("invalid_submission", "$.submission")
    command_envelope = json.loads(encode_domain(submission.command).decode("utf-8"))
    beliefs = []
    for item in command.legacy_belief_writes:
        if type(item) is not Belief:
            raise RunnerSerializationError("invalid_belief", "$.legacy_belief_writes")
        beliefs.append(json.loads(encode_domain(item).decode("utf-8")))
    payload: dict[str, Any] = {
        "agent_id": command.agent_id.value,
        "codec_version": command.codec_version,
        "delivery_acknowledged": command.delivery_acknowledged,
        "delivery_content_hash": command.delivery_content_hash,
        "delivery_id": command.delivery_id,
        "effective_command_kind": command.effective_command_kind,
        "final_confidence": command.final_confidence,
        "has_futures_boundary": command.has_futures_boundary,
        "integrity_hash": command.integrity_hash,
        "invocation_id": command.invocation_id,
        "legacy_belief_writes": beliefs,
        "next_internal_state": {
            "invocation_count": state.invocation_count,
            "last_command_kind": state.last_command_kind,
            "last_intention": (
                None if state.last_intention is None else state.last_intention.value
            ),
            "owner_id": state.owner_id.value,
        },
        "next_status": command.next_status.value,
        "observation_key": list(command.observation_key),
        "prior_status": command.prior_status.value,
        "run_id": command.run_id.value,
        "subjective_batch": (
            None
            if command.subjective_batch is None
            else encode_subjective_mutation_batch(command.subjective_batch)
        ),
        "submission": {
            "agent_id": submission.agent_id.value,
            "command": command_envelope,
            "token": {
                "tick": submission.token.tick.value,
                "value": submission.token.value,
            },
        },
        "tick": command.tick,
    }
    if command.codec_version == FINALIZATION_COMMAND_CODEC_VERSION_V2:
        from typing import cast as _cast

        from agents.cognition.experimentation import ExperimentLedger as _EL
        from agents.cognition.replication import ReplicationLedger as _RL

        payload["replication_state"] = encode_replication_state(
            _cast(_RL, command.replication_ledger)
        )
        payload["scientific_experiment_state"] = (
            encode_scientific_experiment_state(
                _cast(_EL, command.experiment_ledger)
            )
        )
    if command.codec_version == FINALIZATION_COMMAND_CODEC_VERSION_V3:
        from typing import cast as _cast

        from agents.cognition.experimentation import ExperimentLedger as _EL
        from agents.cognition.measurement import MeasurementLedger as _ML
        from agents.cognition.replication import ReplicationLedger as _RL
        from simulation.measurement_checkpoint import encode_measurement_state

        payload["replication_state"] = encode_replication_state(
            _cast(_RL, command.replication_ledger)
        )
        payload["scientific_experiment_state"] = (
            encode_scientific_experiment_state(
                _cast(_EL, command.experiment_ledger)
            )
        )
        payload["measurement_state"] = encode_measurement_state(
            _cast(_ML, command.measurement_ledger)
        )
    if command.codec_version == FINALIZATION_COMMAND_CODEC_VERSION_V4:
        from typing import cast as _cast

        from agents.cognition.experimentation import ExperimentLedger as _EL
        from agents.cognition.measurement import MeasurementLedger as _ML
        from agents.cognition.replication import ReplicationLedger as _RL
        from agents.cognition.scientific_models import (
            ScientificModelLedger as _SML,
        )
        from simulation.measurement_checkpoint import encode_measurement_state
        from simulation.scientific_model_checkpoint import (
            encode_scientific_model_state,
        )

        payload["replication_state"] = (
            None
            if command.replication_ledger is None
            else encode_replication_state(_cast(_RL, command.replication_ledger))
        )
        payload["scientific_experiment_state"] = (
            None
            if command.experiment_ledger is None
            else encode_scientific_experiment_state(
                _cast(_EL, command.experiment_ledger)
            )
        )
        payload["measurement_state"] = (
            None
            if command.measurement_ledger is None
            else encode_measurement_state(_cast(_ML, command.measurement_ledger))
        )
        payload["scientific_model_state"] = encode_scientific_model_state(
            _cast(_SML, command.scientific_model_ledger)
        )
    if command.codec_version == FINALIZATION_COMMAND_CODEC_VERSION_V5:
        from typing import cast as _cast

        from agents.cognition.competing_theories import (
            CompetingTheoryLedger as _CTL,
        )
        from agents.cognition.experimentation import ExperimentLedger as _EL
        from agents.cognition.measurement import MeasurementLedger as _ML
        from agents.cognition.replication import ReplicationLedger as _RL
        from agents.cognition.scientific_models import (
            ScientificModelLedger as _SML,
        )
        from simulation.competing_theory_checkpoint import (
            encode_competing_theory_state,
        )
        from simulation.measurement_checkpoint import encode_measurement_state
        from simulation.scientific_model_checkpoint import (
            encode_scientific_model_state,
        )

        payload["replication_state"] = (
            None
            if command.replication_ledger is None
            else encode_replication_state(_cast(_RL, command.replication_ledger))
        )
        payload["scientific_experiment_state"] = (
            None
            if command.experiment_ledger is None
            else encode_scientific_experiment_state(
                _cast(_EL, command.experiment_ledger)
            )
        )
        payload["measurement_state"] = (
            None
            if command.measurement_ledger is None
            else encode_measurement_state(_cast(_ML, command.measurement_ledger))
        )
        payload["scientific_model_state"] = encode_scientific_model_state(
            _cast(_SML, command.scientific_model_ledger)
        )
        payload["competing_theory_state"] = encode_competing_theory_state(
            _cast(_CTL, command.competing_theory_ledger)
        )
    if command.codec_version == FINALIZATION_COMMAND_CODEC_VERSION_V6:
        from typing import cast as _cast

        from agents.cognition.competing_theories import (
            CompetingTheoryLedger as _CTL,
        )
        from agents.cognition.experimentation import ExperimentLedger as _EL
        from agents.cognition.measurement import MeasurementLedger as _ML
        from agents.cognition.medical_beliefs import (
            MedicalBeliefLedger as _MBL,
        )
        from agents.cognition.replication import ReplicationLedger as _RL
        from agents.cognition.scientific_models import (
            ScientificModelLedger as _SML,
        )
        from simulation.competing_theory_checkpoint import (
            encode_competing_theory_state,
        )
        from simulation.measurement_checkpoint import encode_measurement_state
        from simulation.medical_beliefs_checkpoint import (
            encode_medical_beliefs_state,
        )
        from simulation.scientific_model_checkpoint import (
            encode_scientific_model_state,
        )

        payload["replication_state"] = (
            None
            if command.replication_ledger is None
            else encode_replication_state(_cast(_RL, command.replication_ledger))
        )
        payload["scientific_experiment_state"] = (
            None
            if command.experiment_ledger is None
            else encode_scientific_experiment_state(
                _cast(_EL, command.experiment_ledger)
            )
        )
        payload["measurement_state"] = (
            None
            if command.measurement_ledger is None
            else encode_measurement_state(_cast(_ML, command.measurement_ledger))
        )
        payload["scientific_model_state"] = (
            None
            if command.scientific_model_ledger is None
            else encode_scientific_model_state(
                _cast(_SML, command.scientific_model_ledger)
            )
        )
        payload["competing_theory_state"] = (
            None
            if command.competing_theory_ledger is None
            else encode_competing_theory_state(
                _cast(_CTL, command.competing_theory_ledger)
            )
        )
        payload["medical_beliefs_state"] = encode_medical_beliefs_state(
            _cast(_MBL, command.medical_belief_ledger)
        )
    if command.codec_version == FINALIZATION_COMMAND_CODEC_VERSION_V7:
        from typing import cast as _cast

        from agents.cognition.commons_governance import CommonsLedger as _CGL
        from agents.cognition.competing_theories import (
            CompetingTheoryLedger as _CTL,
        )
        from agents.cognition.experimentation import ExperimentLedger as _EL
        from agents.cognition.measurement import MeasurementLedger as _ML
        from agents.cognition.medical_beliefs import (
            MedicalBeliefLedger as _MBL,
        )
        from agents.cognition.replication import ReplicationLedger as _RL
        from agents.cognition.scientific_models import (
            ScientificModelLedger as _SML,
        )
        from simulation.commons_governance_checkpoint import (
            encode_commons_governance_state,
        )
        from simulation.competing_theory_checkpoint import (
            encode_competing_theory_state,
        )
        from simulation.measurement_checkpoint import encode_measurement_state
        from simulation.medical_beliefs_checkpoint import (
            encode_medical_beliefs_state,
        )
        from simulation.scientific_model_checkpoint import (
            encode_scientific_model_state,
        )

        payload["replication_state"] = (
            None
            if command.replication_ledger is None
            else encode_replication_state(_cast(_RL, command.replication_ledger))
        )
        payload["scientific_experiment_state"] = (
            None
            if command.experiment_ledger is None
            else encode_scientific_experiment_state(
                _cast(_EL, command.experiment_ledger)
            )
        )
        payload["measurement_state"] = (
            None
            if command.measurement_ledger is None
            else encode_measurement_state(_cast(_ML, command.measurement_ledger))
        )
        payload["scientific_model_state"] = (
            None
            if command.scientific_model_ledger is None
            else encode_scientific_model_state(
                _cast(_SML, command.scientific_model_ledger)
            )
        )
        payload["competing_theory_state"] = (
            None
            if command.competing_theory_ledger is None
            else encode_competing_theory_state(
                _cast(_CTL, command.competing_theory_ledger)
            )
        )
        payload["medical_beliefs_state"] = (
            None
            if command.medical_belief_ledger is None
            else encode_medical_beliefs_state(
                _cast(_MBL, command.medical_belief_ledger)
            )
        )
        payload["commons_governance_state"] = encode_commons_governance_state(
            _cast(_CGL, command.commons_governance_ledger)
        )
    _ = (AgentRuntimeStatus, IntentionCode, RunId, Tick, TickToken)
    return payload


def encode_finalization_command(command: object) -> bytes:
    """Canonical UTF-8 bytes for a FinalizationCommand."""
    return _canonical_dumps(finalization_command_to_mapping(command))


def decode_finalization_command(payload: object) -> object:
    """Decode mapping or bytes into a FinalizationCommand."""
    from agents.cognition.models import IntentionCode, InternalAgentState
    from agents.models import AgentId
    from memory.models import Belief
    from simulation.agent_runtime import AgentRuntimeStatus
    from simulation.clock import Tick
    from simulation.lifecycle import ActionSubmission, TickToken
    from simulation.models import RunId
    from simulation.replication_checkpoint import (
        decode_replication_state,
        decode_scientific_experiment_state,
    )
    from simulation.run_control import (
        FINALIZATION_COMMAND_ACCEPTED_VERSIONS,
        FINALIZATION_COMMAND_CODEC_VERSION_V2,
        FINALIZATION_COMMAND_CODEC_VERSION_V3,
        FINALIZATION_COMMAND_CODEC_VERSION_V4,
        FINALIZATION_COMMAND_CODEC_VERSION_V5,
        FINALIZATION_COMMAND_CODEC_VERSION_V6,
        FINALIZATION_COMMAND_CODEC_VERSION_V7,
        FinalizationCommand,
    )
    from simulation.serialization import decode_domain
    from simulation.subjective_serialization import (
        SubjectiveSerializationError,
        decode_subjective_mutation_batch,
    )
    from world.actions import require_agent_command

    if isinstance(payload, (bytes, bytearray)):
        try:
            text = bytes(payload).decode("utf-8")
            data = json.loads(text)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RunnerSerializationError("invalid_json", "$") from exc
    elif isinstance(payload, Mapping):
        data = dict(payload)
    else:
        raise TypeError("decode_finalization_command requires mapping or bytes")
    if not isinstance(data, dict):
        raise RunnerSerializationError("invalid_envelope", "$")
    required = {
        "codec_version",
        "run_id",
        "agent_id",
        "tick",
        "invocation_id",
        "observation_key",
        "prior_status",
        "next_status",
        "effective_command_kind",
        "integrity_hash",
        "next_internal_state",
        "submission",
        "subjective_batch",
        "has_futures_boundary",
        "final_confidence",
        "legacy_belief_writes",
        "delivery_id",
        "delivery_content_hash",
        "delivery_acknowledged",
    }
    version = data.get("codec_version")
    if version not in FINALIZATION_COMMAND_ACCEPTED_VERSIONS:
        raise RunnerSerializationError("unsupported_codec_version", "$.codec_version")
    if version == FINALIZATION_COMMAND_CODEC_VERSION_V2:
        required = required | {
            "replication_state",
            "scientific_experiment_state",
        }
    if version == FINALIZATION_COMMAND_CODEC_VERSION_V3:
        required = required | {
            "replication_state",
            "scientific_experiment_state",
            "measurement_state",
        }
    if version == FINALIZATION_COMMAND_CODEC_VERSION_V4:
        required = required | {
            "replication_state",
            "scientific_experiment_state",
            "measurement_state",
            "scientific_model_state",
        }
    if version == FINALIZATION_COMMAND_CODEC_VERSION_V5:
        required = required | {
            "replication_state",
            "scientific_experiment_state",
            "measurement_state",
            "scientific_model_state",
            "competing_theory_state",
        }
    if version == FINALIZATION_COMMAND_CODEC_VERSION_V6:
        required = required | {
            "replication_state",
            "scientific_experiment_state",
            "measurement_state",
            "scientific_model_state",
            "competing_theory_state",
            "medical_beliefs_state",
        }
    if version == FINALIZATION_COMMAND_CODEC_VERSION_V7:
        required = required | {
            "replication_state",
            "scientific_experiment_state",
            "measurement_state",
            "scientific_model_state",
            "competing_theory_state",
            "medical_beliefs_state",
            "commons_governance_state",
        }
    if set(data) != required:
        raise RunnerSerializationError("invalid_fields", "$")
    state_raw = data["next_internal_state"]
    if not isinstance(state_raw, dict):
        raise RunnerSerializationError("invalid_object", "$.next_internal_state")
    submission_raw = data["submission"]
    if not isinstance(submission_raw, dict):
        raise RunnerSerializationError("invalid_object", "$.submission")
    token_raw = submission_raw.get("token")
    if not isinstance(token_raw, dict):
        raise RunnerSerializationError("invalid_object", "$.submission.token")
    obs_raw = data["observation_key"]
    if not isinstance(obs_raw, list) or len(obs_raw) != 2:
        raise RunnerSerializationError("invalid_observation_key", "$.observation_key")
    beliefs_raw = data["legacy_belief_writes"]
    if not isinstance(beliefs_raw, list):
        raise RunnerSerializationError("invalid_array", "$.legacy_belief_writes")
    try:
        last_intention_raw = state_raw.get("last_intention")
        last_intention = (
            None
            if last_intention_raw is None
            else IntentionCode(str(last_intention_raw))
        )
        command_obj = decode_domain(
            json.dumps(
                submission_raw["command"],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        )
        beliefs: list[Belief] = []
        for index, item in enumerate(beliefs_raw):
            decoded = decode_domain(
                json.dumps(
                    item,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode("utf-8")
            )
            if type(decoded) is not Belief:
                raise RunnerSerializationError(
                    "invalid_belief", f"$.legacy_belief_writes[{index}]"
                )
            beliefs.append(decoded)
        batch_raw = data["subjective_batch"]
        batch = (
            None
            if batch_raw is None
            else decode_subjective_mutation_batch(batch_raw, path="$.subjective_batch")
        )
        replication_ledger = None
        experiment_ledger = None
        measurement_ledger = None
        if version in {
            FINALIZATION_COMMAND_CODEC_VERSION_V2,
            FINALIZATION_COMMAND_CODEC_VERSION_V3,
        }:
            owner = AgentId(str(data["agent_id"]))
            replication_ledger = decode_replication_state(
                data["replication_state"], owner
            )
            experiment_ledger = decode_scientific_experiment_state(
                data["scientific_experiment_state"], owner
            )
        if version == FINALIZATION_COMMAND_CODEC_VERSION_V3:
            from simulation.measurement_checkpoint import (
                decode_measurement_state,
            )

            measurement_ledger = decode_measurement_state(
                data["measurement_state"], AgentId(str(data["agent_id"]))
            )
        scientific_model_ledger = None
        competing_theory_ledger = None
        if version in {
            FINALIZATION_COMMAND_CODEC_VERSION_V4,
            FINALIZATION_COMMAND_CODEC_VERSION_V5,
            FINALIZATION_COMMAND_CODEC_VERSION_V6,
            FINALIZATION_COMMAND_CODEC_VERSION_V7,
        }:
            from simulation.measurement_checkpoint import (
                decode_measurement_state,
            )
            from simulation.scientific_model_checkpoint import (
                decode_scientific_model_state,
            )

            owner = AgentId(str(data["agent_id"]))
            if data["replication_state"] is not None:
                replication_ledger = decode_replication_state(
                    data["replication_state"], owner
                )
            if data["scientific_experiment_state"] is not None:
                experiment_ledger = decode_scientific_experiment_state(
                    data["scientific_experiment_state"], owner
                )
            if data["measurement_state"] is not None:
                measurement_ledger = decode_measurement_state(
                    data["measurement_state"], owner
                )
            if data["scientific_model_state"] is not None:
                scientific_model_ledger = decode_scientific_model_state(
                    data["scientific_model_state"], owner
                )
            if version in {
                FINALIZATION_COMMAND_CODEC_VERSION_V5,
                FINALIZATION_COMMAND_CODEC_VERSION_V6,
                FINALIZATION_COMMAND_CODEC_VERSION_V7,
            }:
                from simulation.competing_theory_checkpoint import (
                    decode_competing_theory_state,
                )

                if data["competing_theory_state"] is not None:
                    competing_theory_ledger = decode_competing_theory_state(
                        data["competing_theory_state"], owner
                    )
        medical_belief_ledger = None
        if version == FINALIZATION_COMMAND_CODEC_VERSION_V6:
            from simulation.medical_beliefs_checkpoint import (
                decode_medical_beliefs_state,
            )

            medical_belief_ledger = decode_medical_beliefs_state(
                data["medical_beliefs_state"], AgentId(str(data["agent_id"]))
            )
        commons_governance_ledger = None
        if version == FINALIZATION_COMMAND_CODEC_VERSION_V7:
            from simulation.commons_governance_checkpoint import (
                decode_commons_governance_state,
            )
            from simulation.medical_beliefs_checkpoint import (
                decode_medical_beliefs_state,
            )

            owner = AgentId(str(data["agent_id"]))
            if data["medical_beliefs_state"] is not None:
                medical_belief_ledger = decode_medical_beliefs_state(
                    data["medical_beliefs_state"], owner
                )
            commons_governance_ledger = decode_commons_governance_state(
                data["commons_governance_state"], owner
            )
        return FinalizationCommand(
            codec_version=str(data["codec_version"]),
            run_id=RunId(str(data["run_id"])),
            agent_id=AgentId(str(data["agent_id"])),
            tick=int(data["tick"]),
            invocation_id=str(data["invocation_id"]),
            observation_key=(int(obs_raw[0]), int(obs_raw[1])),
            prior_status=AgentRuntimeStatus(str(data["prior_status"])),
            next_status=AgentRuntimeStatus(str(data["next_status"])),
            effective_command_kind=str(data["effective_command_kind"]),
            integrity_hash=str(data["integrity_hash"]),
            next_internal_state=InternalAgentState(
                owner_id=AgentId(str(state_raw["owner_id"])),
                invocation_count=int(state_raw["invocation_count"]),
                last_intention=last_intention,
                last_command_kind=state_raw.get("last_command_kind"),
            ),
            submission=ActionSubmission(
                token=TickToken(
                    value=str(token_raw["value"]),
                    tick=Tick(int(token_raw["tick"])),
                ),
                agent_id=AgentId(str(submission_raw["agent_id"])),
                command=require_agent_command(command_obj),
            ),
            subjective_batch=batch,
            has_futures_boundary=bool(data["has_futures_boundary"]),
            final_confidence=float(data["final_confidence"]),
            legacy_belief_writes=tuple(beliefs),
            delivery_id=data["delivery_id"],
            delivery_content_hash=data["delivery_content_hash"],
            delivery_acknowledged=bool(data["delivery_acknowledged"]),
            replication_ledger=replication_ledger,
            experiment_ledger=experiment_ledger,
            measurement_ledger=measurement_ledger,
            scientific_model_ledger=scientific_model_ledger,
            competing_theory_ledger=competing_theory_ledger,
            medical_belief_ledger=medical_belief_ledger,
            commons_governance_ledger=commons_governance_ledger,
        )
    except RunnerSerializationError:
        raise
    except SubjectiveSerializationError as exc:
        raise RunnerSerializationError(exc.code, exc.path) from None
    except (TypeError, ValueError, KeyError) as exc:
        raise RunnerSerializationError("invalid_model", "$") from exc
