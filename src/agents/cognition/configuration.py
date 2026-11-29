"""Cognition-owned loop configuration and factory.

This module never imports ``simulation`` or ``experiments``. Runner modes are
translated at the composition boundary into these cognition-local policies.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from agents.cognition.accounting_ledgers import (
    ACCOUNTING_LEDGERS_POLICY_VERSION,
    AccountingLedgerPolicy,
    default_accounting_ledger_policy,
)
from agents.cognition.artifacts import ArtifactInterpretationMode
from agents.cognition.borders import (
    BordersPolicy,
    default_borders_policy,
)
from agents.cognition.budget import (
    CognitiveBudgetPolicy,
    default_cognitive_budget_policy,
)
from agents.cognition.collective_decisions import (
    CollectiveDecisionPolicy,
    default_collective_decision_policy,
)
from agents.cognition.communication_strategy import (
    CommunicationStrategyPolicy,
    default_communication_strategy_policy,
)
from agents.cognition.competence import (
    CompetenceBeliefPolicy,
    default_competence_belief_policy,
)
from agents.cognition.contracts import (
    EmotionalStateAppraiser,
    FutureImagination,
    GoalManager,
    MemoryRetriever,
    MotivationEvaluator,
)
from agents.cognition.counterfactual import (
    CounterfactualPolicy,
    default_counterfactual_policy,
)
from agents.cognition.credit_relationships import (
    CREDIT_RELATIONSHIPS_POLICY_VERSION,
    CreditRelationshipPolicy,
    default_credit_relationship_policy,
)
from agents.cognition.cultural_narratives import (
    CulturalNarrativePolicy,
    default_cultural_narrative_policy,
)
from agents.cognition.delegation_representation import (
    REPRESENTATION_POLICY_VERSION,
    RepresentationPolicy,
    default_representation_policy,
)
from agents.cognition.diplomacy import (
    DIPLOMACY_POLICY_VERSION,
    DiplomacyPolicy,
    default_diplomacy_policy,
)
from agents.cognition.emergent_prices import (
    EMERGENT_PRICES_POLICY_VERSION,
    EmergentPricePolicy,
    default_emergent_price_policy,
)
from agents.cognition.epistemic import EpistemicPolicy, default_epistemic_policy
from agents.cognition.evidence_testimony import (
    EVIDENCE_TESTIMONY_POLICY_VERSION,
    EvidencePolicy,
    default_evidence_policy,
)
from agents.cognition.formal_rules import (
    FORMAL_RULE_POLICY_VERSION,
    FormalRulePolicy,
    default_formal_rule_policy,
)
from agents.cognition.group_formation import (
    GroupFormationPolicy,
    default_group_formation_policy,
)
from agents.cognition.institution_concepts import (
    InstitutionConceptPolicy,
    default_institution_concept_policy,
)
from agents.cognition.institutional_decay import (
    InstitutionDecayPolicy,
    default_institutional_decay_policy,
)
from agents.cognition.institutional_memory import (
    InstitutionalMemoryPolicy,
    default_institutional_memory_policy,
)
from agents.cognition.legal_disputes import (
    DISPUTE_POLICY_VERSION,
    DisputePolicy,
    default_dispute_policy,
)
from agents.cognition.loop import CognitiveLoop
from agents.cognition.market_institutions import (
    MARKET_INSTITUTIONS_POLICY_VERSION,
    MarketInstitutionPolicy,
    default_market_institution_policy,
)
from agents.cognition.mediation import (
    MediationPolicy,
    default_mediation_policy,
)
from agents.cognition.migration_displacement import (
    MigrationDisplacementPolicy,
    default_migration_displacement_policy,
)
from agents.cognition.offices import (
    OfficeConceptPolicy,
    default_office_concept_policy,
)
from agents.cognition.organization_agency import (
    ORGANIZATION_AGENCY_POLICY_VERSION,
    OrganizationAgencyPolicy,
    default_organization_agency_policy,
)
from agents.cognition.organization_concepts import (
    ORGANIZATION_CONCEPT_POLICY_VERSION,
    OrganizationConceptPolicy,
    default_organization_concept_policy,
)
from agents.cognition.organization_operations import (
    ORGANIZATION_OPERATION_POLICY_VERSION,
    OrganizationOperationPolicy,
    default_organization_operation_policy,
)
from agents.cognition.organized_conflict import (
    ORGANIZED_CONFLICT_POLICY_VERSION,
    OrganizedConflictPolicy,
    default_organized_conflict_policy,
)
from agents.cognition.production import ProductionKnowledgeMode
from agents.cognition.prospective import ProspectivePolicy, default_prospective_policy
from agents.cognition.reflection import ReflectionPolicy
from agents.cognition.reputation import (
    ReputationFormationPolicy,
    default_reputation_policy,
)
from agents.cognition.semantic_naming import (
    SemanticNamingPolicy,
    default_semantic_naming_policy,
)
from agents.cognition.social_conventions import (
    SocialConventionPolicy,
    default_social_convention_policy,
)
from agents.cognition.social_norms import (
    SocialNormPolicy,
    default_social_norm_policy,
)
from agents.cognition.symbolic_language import (
    SymbolicLanguagePolicy,
    default_symbolic_language_policy,
)
from agents.cognition.territorial import (
    TerritorialClaimPolicy,
    default_territorial_claim_policy,
)
from agents.cognition.theory_of_mind import (
    TheoryOfMindPolicy,
    default_theory_of_mind_policy,
)
from agents.cognition.translation import (
    TranslationPolicy,
    default_translation_policy,
)
from agents.cognition.world_model import WorldModelPolicy, default_world_model_policy
from agents.models import (
    REQUIRED_DRIVE_KINDS,
    AgentId,
    DriveDisposition,
    DriveKind,
    DriveProfile,
)

_LOG = logging.getLogger("agents.cognition.configuration")

COGNITION_FACTORY_VERSION: Final[str] = "cognition-factory-v1"
MEMORY_POLICY_VERSION: Final[str] = "memory-policy-v1"
IMAGINATION_POLICY_VERSION: Final[str] = "imagination-policy-v1"
MORTALITY_APPRAISAL_POLICY_VERSION: Final[str] = "mortality-appraisal-policy-v1"
GOAL_MANAGEMENT_POLICY_VERSION: Final[str] = "goals.v1"
EMOTIONAL_STATE_POLICY_VERSION: Final[str] = "emotion.v1"

_OVERRIDEABLE: Final[frozenset[DriveKind]] = frozenset(
    {
        DriveKind.CURIOSITY,
        DriveKind.SAFETY,
        DriveKind.BELONGING,
        DriveKind.STATUS,
    }
)


class CognitionMemoryMode(StrEnum):
    """Closed memory retrieval treatments owned by cognition."""

    REFERENCE = "reference"
    RECONSTRUCTIVE = "reconstructive"
    RECONSTRUCTIVE_V2 = "reconstructive_v2"


class CognitionImaginationMode(StrEnum):
    """Closed imagination treatments. Disabled is non-counterfactual."""

    DISABLED = "disabled"
    ENABLED = "enabled"


class CognitionMortalityAppraisalMode(StrEnum):
    """Whether motivation appraises mortality/opportunity foreclosure."""

    DISABLED = "disabled"
    ENABLED = "enabled"


class CognitionGoalManagementMode(StrEnum):
    """Hierarchical goal-management treatment for ``CognitiveLoop``."""

    ENABLED = "enabled"
    PASSTHROUGH = "passthrough"


class CognitionEmotionalStateMode(StrEnum):
    """Short-term emotional-state treatment for ``CognitiveLoop``."""

    ENABLED = "enabled"
    PASSTHROUGH = "passthrough"


class CognitionConsolidationMode(StrEnum):
    """Lockstep with ``simulation.ConsolidationMode``. Default is disabled."""

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"
    LLM_ASSISTED = "llm_assisted"


class CognitionReflectionMode(StrEnum):
    """Lockstep with ``simulation.ReflectionMode``. Default is disabled."""

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"
    LLM_ASSISTED = "llm_assisted"


class CognitionIdentityMode(StrEnum):
    """History-derived self-beliefs. Passthrough leaves the V1 self-model."""

    PASSTHROUGH = "passthrough"
    ENABLED = "enabled"


class CognitionWorldModelMode(StrEnum):
    """Causal world-model treatment. Passthrough leaves commands unchanged."""

    PASSTHROUGH = "passthrough"
    ENABLED = "enabled"


class CognitionTheoryOfMindMode(StrEnum):
    """First-order theory of mind. Passthrough stores no hypotheses."""

    PASSTHROUGH = "passthrough"
    ENABLED = "enabled"


class CognitionProspectiveMode(StrEnum):
    """Bounded prospective imagination. Disabled keeps the one-step path.

    Lockstep with ``simulation.ProspectiveImaginationMode``. This is not a
    ``V2CapabilityFlags`` slot.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"
    LLM_ASSISTED = "llm_assisted"


class CognitionCounterfactualMode(StrEnum):
    """Subjective counterfactuals. Disabled captures nothing.

    Lockstep with ``simulation.CounterfactualMode``. This is not a
    ``V2CapabilityFlags`` slot.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"
    LLM_ASSISTED = "llm_assisted"


class CognitionCommunicationStrategyMode(StrEnum):
    """Per-utterance strategy. Disabled leaves commands and audits unchanged.

    Lockstep with ``simulation.CommunicationStrategyMode``. This is not a
    ``V2CapabilityFlags`` slot.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionReputationMode(StrEnum):
    """Owner-scoped reputation ledger. Disabled leaves the snapshot unset.

    Lockstep with ``simulation.ReputationMode``. This is not a
    ``V2CapabilityFlags`` slot.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionSkillLearningMode(StrEnum):
    """Opt-in skill learning. Disabled does not change probabilities or beliefs.

    Lockstep with ``simulation.SkillLearningMode``. This is not a
    ``V2CapabilityFlags`` slot.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionTeachingInteractionMode(StrEnum):
    """Opt-in teaching acts. Disabled does not change skill growth or beliefs.

    Lockstep with ``simulation.TeachingInteractionMode``. This is not a
    ``V2CapabilityFlags`` slot.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionTerritorialClaimMode(StrEnum):
    """Owner-scoped claim ledger. Disabled leaves the snapshot field unset.

    Lockstep with ``simulation.TerritorialClaimMode``. This is not a
    ``V2CapabilityFlags`` slot. ``DISABLED`` does not allocate a ledger.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionBordersMode(StrEnum):
    """Owner-scoped domain beliefs. Disabled allocates no ledger.

    Internal to the cognition factory. It is not a runner key, a capability
    flag, or a schema version.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionMigrationDisplacementMode(StrEnum):
    """Owner-scoped migration-displacement beliefs. Disabled allocates no ledger.

    Internal to the cognition factory. It is derived from the owned
    ``organizations`` V4 context, the owned ``multi_polity_migration`` V3 flag,
    and deterministic regional migration. It is not a runner key, a capability
    flag, or a schema version.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionGroupFormationMode(StrEnum):
    """Owner-scoped membership ledger. Disabled leaves the snapshot field unset.

    Lockstep with ``simulation.GroupFormationMode``. This is not a
    ``V2CapabilityFlags`` slot. ``DISABLED`` does not allocate a ledger.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionSocialNormMode(StrEnum):
    """Owner-scoped norm ledger. Disabled leaves the snapshot field unset.

    Lockstep with ``simulation.SocialNormMode``. This is not a
    ``V2CapabilityFlags`` slot. ``DISABLED`` does not allocate a ledger.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionSocialConventionMode(StrEnum):
    """Owner-scoped convention ledger. Disabled leaves the snapshot field unset.

    Lockstep with ``simulation.SocialConventionMode``. This is not a
    ``V2CapabilityFlags`` slot. ``DISABLED`` does not allocate a ledger.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionSemanticNamingMode(StrEnum):
    """Owner-scoped terminology ledger. Disabled leaves the snapshot field unset.

    Lockstep with ``simulation.SemanticNamingMode``. This is not a
    ``V2CapabilityFlags`` slot. ``DISABLED`` does not allocate a ledger.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionSymbolicLanguageMode(StrEnum):
    """Owner-scoped bounded compositional symbols. Disabled leaves field unset.

    Lockstep with ``simulation.SymbolicLanguageMode``. This is not a
    ``V2CapabilityFlags`` slot. ``DISABLED`` does not allocate a ledger.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionTranslationMode(StrEnum):
    """Owner-scoped translation hypotheses. Disabled allocates nothing.

    Lockstep with ``simulation.TranslationMode``. Requires deterministic
    semantic naming. This is not a capability flag.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionInstitutionConceptMode(StrEnum):
    """Owner-scoped institution concepts. Disabled allocates nothing.

    Lockstep with ``simulation.InstitutionConceptMode``. This is not a
    capability flag and requires no semantic naming mode.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionOfficeSuccessionMode(StrEnum):
    """Owner-scoped office concepts. Disabled allocates nothing.

    Lockstep with ``simulation.OfficeSuccessionMode``. This is not a
    capability flag and requires no institution mode.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionOrganizationMode(StrEnum):
    """Owner-scoped organization concepts. Disabled allocates nothing.

    Lockstep with ``simulation.V4CapabilityFlags.organizations``. This is a
    cognition mode, not a capability flag.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionMarketMode(StrEnum):
    """Owner-scoped market-like institution beliefs. Disabled allocates nothing.

    Lockstep with ``simulation.V4CapabilityFlags.markets_credit``. This is a
    cognition mode, not a capability flag.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionPriceMode(StrEnum):
    """Owner-scoped price expectations. Disabled allocates nothing.

    Active only when ``simulation.V4CapabilityFlags.markets_credit`` and the
    V3-18 ``subjective_valuation`` spec are both present. This is a cognition
    mode, not a capability flag and not a runner schema.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionCreditMode(StrEnum):
    """Owner-scoped credit relationships. Disabled allocates nothing.

    Active only when ``simulation.V4CapabilityFlags.markets_credit`` and the
    V3-17 ``structured_commitments`` spec are both present. This is a cognition
    mode, not a capability flag and not a runner schema.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionAccountingLedgerMode(StrEnum):
    """Owner-scoped accounting interpretations. Disabled allocates nothing.

    Active only when ``simulation.V4CapabilityFlags.organizations`` and the
    V3-11 ``durable_records`` spec are both present. This is a cognition mode,
    not a capability flag and not a runner schema.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionFormalRuleMode(StrEnum):
    """Owner-scoped formal social rules. Disabled allocates nothing.

    Lockstep with ``simulation.V4CapabilityFlags.formal_rules``. This is a
    cognition mode, not a capability flag.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionScientificHypothesesMode(StrEnum):
    """Owner-scoped testable hypotheses. Disabled allocates nothing.

    Lockstep with ``simulation.V4CapabilityFlags.science``. This is a cognition
    mode, not a capability flag or per-agent runner key.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionDisputeMode(StrEnum):
    """Owner-scoped structured disputes. Disabled allocates nothing.

    Lockstep with ``simulation.V4CapabilityFlags.legal_disputes``. This is a
    run-level cognition mode, not a per-agent runner key.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionEvidenceMode(StrEnum):
    """Owner-scoped evidence and testimony. Disabled allocates nothing.

    Lockstep with ``simulation.V4CapabilityFlags.legal_disputes``. This is a
    run-level cognition mode, not a capability flag and not a per-agent runner
    key.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionRepresentationMode(StrEnum):
    """Owner-scoped delegation and representation. Disabled allocates nothing.

    Lockstep with ``simulation.V4CapabilityFlags.organizations``. This is a
    run-level cognition mode, not a capability flag and not a per-agent runner
    key.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionDiplomacyMode(StrEnum):
    """Owner-scoped inter-society diplomacy. Disabled allocates nothing.

    Lockstep with ``simulation.V4CapabilityFlags.diplomacy``. This is a
    run-level cognition mode, not a capability flag and not a per-agent runner
    key.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionOrganizedConflictMode(StrEnum):
    """Owner-scoped organized conflict beliefs. Disabled allocates nothing.

    Lockstep with ``simulation.V4CapabilityFlags.organized_conflict``. This is a
    run-level cognition mode, not a capability flag and not a per-agent runner
    key.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionCollectiveDecisionMode(StrEnum):
    """Owner-scoped collective decisions. Disabled allocates nothing.

    Lockstep with ``simulation.CollectiveDecisionMode``. This is not a
    capability flag and requires no office or institution mode.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionMediationMode(StrEnum):
    """Owner-scoped voluntary mediation. Disabled allocates nothing.

    Lockstep with ``simulation.MediationMode``. This is not a capability flag
    and requires no office, institution, or collective-decision mode.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionInstitutionalDecayMode(StrEnum):
    """Owner-scoped institutional decay. Disabled allocates nothing.

    Lockstep with ``simulation.InstitutionalDecayMode``. This is not a
    capability flag and requires the same owner's institution concepts.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionInstitutionalMemoryMode(StrEnum):
    """Owner-scoped institutional information. Disabled allocates nothing.

    Lockstep with ``simulation.InstitutionalMemoryMode``. This is not a
    capability flag and requires an owner-local role or procedure mode.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionCulturalNarrativeMode(StrEnum):
    """Owner-scoped narrative ledger. Disabled leaves the snapshot field unset.

    Lockstep with ``simulation.CulturalNarrativeMode``. This is not a
    ``V2CapabilityFlags`` slot. ``DISABLED`` does not allocate a ledger.
    """

    DISABLED = "disabled"
    DETERMINISTIC = "deterministic"


class CognitionBudgetMode(StrEnum):
    """Per-tick computational budget. Disabled leaves stage-local caps alone.

    Lockstep with ``simulation.CognitiveBudgetMode``. This is not a
    ``V2CapabilityFlags`` slot. ``DISABLED`` does not construct a ledger.
    """

    DISABLED = "disabled"
    ENFORCED = "enforced"


def _unit_interval(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name}: not_unit_interval")
    number = float(value)
    if not math.isfinite(number) or number < 0.0 or number > 1.0:
        raise ValueError(f"{name}: not_unit_interval")
    return 0.0 if number == 0.0 else number


@dataclass(frozen=True, slots=True)
class CognitionDriveOverride:
    """Sparse override for one experiment-controlled drive disposition."""

    kind: DriveKind
    baseline: float | None = None
    sensitivity: float | None = None

    def __post_init__(self) -> None:
        if type(self.kind) is not DriveKind:
            raise TypeError("CognitionDriveOverride.kind must be DriveKind")
        if self.kind not in _OVERRIDEABLE:
            raise ValueError("CognitionDriveOverride.kind is not overrideable")
        if self.baseline is None and self.sensitivity is None:
            raise ValueError("CognitionDriveOverride requires baseline or sensitivity")
        if self.baseline is not None:
            object.__setattr__(
                self, "baseline", _unit_interval("baseline", self.baseline)
            )
        if self.sensitivity is not None:
            object.__setattr__(
                self, "sensitivity", _unit_interval("sensitivity", self.sensitivity)
            )


@dataclass(frozen=True, slots=True)
class CognitionLoopConfig:
    """Explicit policies used to assemble a fixed ``CognitiveLoop``."""

    memory_mode: CognitionMemoryMode = CognitionMemoryMode.RECONSTRUCTIVE
    imagination_mode: CognitionImaginationMode = CognitionImaginationMode.ENABLED
    mortality_appraisal_mode: CognitionMortalityAppraisalMode = (
        CognitionMortalityAppraisalMode.ENABLED
    )
    goal_management_mode: CognitionGoalManagementMode = (
        CognitionGoalManagementMode.ENABLED
    )
    emotional_state_mode: CognitionEmotionalStateMode = (
        CognitionEmotionalStateMode.PASSTHROUGH
    )
    consolidation_mode: CognitionConsolidationMode = CognitionConsolidationMode.DISABLED
    reflection_mode: CognitionReflectionMode = CognitionReflectionMode.DISABLED
    reflection_policy: ReflectionPolicy | None = None
    identity_mode: CognitionIdentityMode = CognitionIdentityMode.PASSTHROUGH
    world_model_mode: CognitionWorldModelMode = CognitionWorldModelMode.PASSTHROUGH
    world_model_policy: WorldModelPolicy | None = None
    theory_of_mind_mode: CognitionTheoryOfMindMode = (
        CognitionTheoryOfMindMode.PASSTHROUGH
    )
    theory_of_mind_policy: TheoryOfMindPolicy | None = None
    epistemic_policy: EpistemicPolicy | None = None
    prospective_mode: CognitionProspectiveMode = CognitionProspectiveMode.DISABLED
    prospective_policy: ProspectivePolicy | None = None
    counterfactual_mode: CognitionCounterfactualMode = (
        CognitionCounterfactualMode.DISABLED
    )
    counterfactual_policy: CounterfactualPolicy | None = None
    communication_strategy_mode: CognitionCommunicationStrategyMode = (
        CognitionCommunicationStrategyMode.DISABLED
    )
    communication_strategy_policy: CommunicationStrategyPolicy | None = None
    reputation_mode: CognitionReputationMode = CognitionReputationMode.DISABLED
    reputation_policy: ReputationFormationPolicy | None = None
    skill_learning_mode: CognitionSkillLearningMode = (
        CognitionSkillLearningMode.DISABLED
    )
    competence_belief_policy: CompetenceBeliefPolicy | None = None
    teaching_interaction_mode: CognitionTeachingInteractionMode = (
        CognitionTeachingInteractionMode.DISABLED
    )
    teaching_claim_policy: object | None = None
    territorial_claim_mode: CognitionTerritorialClaimMode = (
        CognitionTerritorialClaimMode.DISABLED
    )
    territorial_claim_policy: TerritorialClaimPolicy | None = None
    borders_mode: CognitionBordersMode = CognitionBordersMode.DISABLED
    borders_policy: BordersPolicy | None = None
    migration_displacement_mode: CognitionMigrationDisplacementMode = (
        CognitionMigrationDisplacementMode.DISABLED
    )
    migration_displacement_policy: MigrationDisplacementPolicy | None = None
    group_formation_mode: CognitionGroupFormationMode = (
        CognitionGroupFormationMode.DISABLED
    )
    group_formation_policy: GroupFormationPolicy | None = None
    social_norm_mode: CognitionSocialNormMode = CognitionSocialNormMode.DISABLED
    social_norm_policy: SocialNormPolicy | None = None
    social_convention_mode: CognitionSocialConventionMode = (
        CognitionSocialConventionMode.DISABLED
    )
    social_convention_policy: SocialConventionPolicy | None = None
    artifact_interpretation_mode: ArtifactInterpretationMode = (
        ArtifactInterpretationMode.DISABLED
    )
    semantic_naming_mode: CognitionSemanticNamingMode = (
        CognitionSemanticNamingMode.DISABLED
    )
    semantic_naming_policy: SemanticNamingPolicy | None = None
    symbolic_language_mode: CognitionSymbolicLanguageMode = (
        CognitionSymbolicLanguageMode.DISABLED
    )
    symbolic_language_policy: SymbolicLanguagePolicy | None = None
    translation_mode: CognitionTranslationMode = CognitionTranslationMode.DISABLED
    translation_policy: TranslationPolicy | None = None
    institution_concept_mode: CognitionInstitutionConceptMode = (
        CognitionInstitutionConceptMode.DISABLED
    )
    institution_concept_policy: InstitutionConceptPolicy | None = None
    office_succession_mode: CognitionOfficeSuccessionMode = (
        CognitionOfficeSuccessionMode.DISABLED
    )
    office_concept_policy: OfficeConceptPolicy | None = None
    collective_decision_mode: CognitionCollectiveDecisionMode = (
        CognitionCollectiveDecisionMode.DISABLED
    )
    collective_decision_policy: CollectiveDecisionPolicy | None = None
    mediation_mode: CognitionMediationMode = CognitionMediationMode.DISABLED
    mediation_policy: MediationPolicy | None = None
    institutional_memory_mode: CognitionInstitutionalMemoryMode = (
        CognitionInstitutionalMemoryMode.DISABLED
    )
    institutional_memory_policy: InstitutionalMemoryPolicy | None = None
    institutional_decay_mode: CognitionInstitutionalDecayMode = (
        CognitionInstitutionalDecayMode.DISABLED
    )
    institutional_decay_policy: InstitutionDecayPolicy | None = None
    organization_concept_mode: CognitionOrganizationMode = (
        CognitionOrganizationMode.DISABLED
    )
    organization_concept_policy: OrganizationConceptPolicy | None = None
    organization_operation_policy: OrganizationOperationPolicy | None = None
    organization_agency_policy: OrganizationAgencyPolicy | None = None
    market_institution_mode: CognitionMarketMode = CognitionMarketMode.DISABLED
    market_institution_policy: MarketInstitutionPolicy | None = None
    price_expectation_mode: CognitionPriceMode = CognitionPriceMode.DISABLED
    price_expectation_policy: EmergentPricePolicy | None = None
    credit_relationship_mode: CognitionCreditMode = CognitionCreditMode.DISABLED
    credit_relationship_policy: CreditRelationshipPolicy | None = None
    accounting_ledger_mode: CognitionAccountingLedgerMode = (
        CognitionAccountingLedgerMode.DISABLED
    )
    accounting_ledger_policy: AccountingLedgerPolicy | None = None
    formal_rule_mode: CognitionFormalRuleMode = CognitionFormalRuleMode.DISABLED
    formal_rule_policy: FormalRulePolicy | None = None
    scientific_hypotheses_mode: CognitionScientificHypothesesMode = (
        CognitionScientificHypothesesMode.DISABLED
    )
    scientific_hypotheses_policy: str = "scientific-hypotheses.v1"
    dispute_mode: CognitionDisputeMode = CognitionDisputeMode.DISABLED
    dispute_policy: DisputePolicy | None = None
    evidence_mode: CognitionEvidenceMode = CognitionEvidenceMode.DISABLED
    evidence_policy: EvidencePolicy | None = None
    representation_mode: CognitionRepresentationMode = (
        CognitionRepresentationMode.DISABLED
    )
    representation_policy: RepresentationPolicy | None = None
    diplomacy_mode: CognitionDiplomacyMode = CognitionDiplomacyMode.DISABLED
    diplomacy_policy: DiplomacyPolicy | None = None
    organized_conflict_mode: CognitionOrganizedConflictMode = (
        CognitionOrganizedConflictMode.DISABLED
    )
    organized_conflict_policy: OrganizedConflictPolicy | None = None
    cultural_narrative_mode: CognitionCulturalNarrativeMode = (
        CognitionCulturalNarrativeMode.DISABLED
    )
    cultural_narrative_policy: CulturalNarrativePolicy | None = None
    generational_narrative_spec_digest: str | None = None
    cognitive_budget_mode: CognitionBudgetMode = CognitionBudgetMode.DISABLED
    cognitive_budget_policy: CognitiveBudgetPolicy | None = None
    production_knowledge_mode: ProductionKnowledgeMode = (
        ProductionKnowledgeMode.DISABLED
    )
    supply_chains_active: bool = False
    drive_overrides: tuple[CognitionDriveOverride, ...] = ()
    memory_policy_version: str = MEMORY_POLICY_VERSION
    imagination_policy_version: str = IMAGINATION_POLICY_VERSION
    mortality_appraisal_policy_version: str = MORTALITY_APPRAISAL_POLICY_VERSION
    goal_management_policy_version: str = GOAL_MANAGEMENT_POLICY_VERSION
    emotional_state_policy_version: str = EMOTIONAL_STATE_POLICY_VERSION
    factory_version: str = COGNITION_FACTORY_VERSION

    def __post_init__(self) -> None:
        if type(self.memory_mode) is not CognitionMemoryMode:
            raise TypeError("memory_mode must be CognitionMemoryMode")
        if type(self.imagination_mode) is not CognitionImaginationMode:
            raise TypeError("imagination_mode must be CognitionImaginationMode")
        if type(self.mortality_appraisal_mode) is not CognitionMortalityAppraisalMode:
            raise TypeError(
                "mortality_appraisal_mode must be CognitionMortalityAppraisalMode"
            )
        if type(self.goal_management_mode) is not CognitionGoalManagementMode:
            raise TypeError("goal_management_mode must be CognitionGoalManagementMode")
        if type(self.emotional_state_mode) is not CognitionEmotionalStateMode:
            raise TypeError("emotional_state_mode must be CognitionEmotionalStateMode")
        if type(self.consolidation_mode) is not CognitionConsolidationMode:
            _LOG.error("invalid_enum path=consolidation_mode reason_code=invalid_mode")
            raise TypeError("consolidation_mode must be CognitionConsolidationMode")
        if type(self.reflection_mode) is not CognitionReflectionMode:
            _LOG.error("invalid_enum path=reflection_mode reason_code=invalid_mode")
            raise TypeError("reflection_mode must be CognitionReflectionMode")
        if type(self.identity_mode) is not CognitionIdentityMode:
            _LOG.error("invalid_enum path=identity_mode reason_code=invalid_mode")
            raise TypeError("identity_mode must be CognitionIdentityMode")
        if type(self.world_model_mode) is not CognitionWorldModelMode:
            _LOG.error("invalid_enum path=world_model_mode reason_code=invalid_mode")
            raise TypeError("world_model_mode must be CognitionWorldModelMode")
        if self.world_model_policy is None:
            if self.world_model_mode is CognitionWorldModelMode.ENABLED:
                object.__setattr__(
                    self,
                    "world_model_policy",
                    default_world_model_policy(allow_provider=False),
                )
        elif type(self.world_model_policy) is not WorldModelPolicy:
            _LOG.error("invalid_enum path=world_model_policy reason_code=invalid_type")
            raise TypeError("world_model_policy must be WorldModelPolicy or None")
        if type(self.theory_of_mind_mode) is not CognitionTheoryOfMindMode:
            _LOG.error("invalid_enum path=theory_of_mind_mode reason_code=invalid_mode")
            raise TypeError("theory_of_mind_mode must be CognitionTheoryOfMindMode")
        if self.theory_of_mind_policy is None:
            if self.theory_of_mind_mode is CognitionTheoryOfMindMode.ENABLED:
                object.__setattr__(
                    self,
                    "theory_of_mind_policy",
                    default_theory_of_mind_policy(allow_provider=False),
                )
        elif type(self.theory_of_mind_policy) is not TheoryOfMindPolicy:
            _LOG.error(
                "invalid_enum path=theory_of_mind_policy reason_code=invalid_type"
            )
            raise TypeError("theory_of_mind_policy must be TheoryOfMindPolicy or None")
        if self.theory_of_mind_mode is not CognitionTheoryOfMindMode.ENABLED:
            object.__setattr__(self, "epistemic_policy", None)
        elif self.epistemic_policy is None:
            object.__setattr__(self, "epistemic_policy", default_epistemic_policy())
        elif type(self.epistemic_policy) is not EpistemicPolicy:
            _LOG.error("invalid_enum path=epistemic_policy reason_code=invalid_type")
            raise TypeError("epistemic_policy must be EpistemicPolicy or None")
        if type(self.prospective_mode) is not CognitionProspectiveMode:
            _LOG.error("invalid_enum path=prospective_mode reason_code=invalid_mode")
            raise TypeError("prospective_mode must be CognitionProspectiveMode")
        if self.prospective_mode is CognitionProspectiveMode.DISABLED:
            object.__setattr__(self, "prospective_policy", None)
        elif self.prospective_policy is None:
            object.__setattr__(
                self,
                "prospective_policy",
                default_prospective_policy(
                    allow_provider=(
                        self.prospective_mode is CognitionProspectiveMode.LLM_ASSISTED
                    )
                ),
            )
        elif type(self.prospective_policy) is not ProspectivePolicy:
            _LOG.error("invalid_enum path=prospective_policy reason_code=invalid_type")
            raise TypeError("prospective_policy must be ProspectivePolicy or None")
        if type(self.counterfactual_mode) is not CognitionCounterfactualMode:
            _LOG.error("invalid_enum path=counterfactual_mode reason_code=invalid_mode")
            raise TypeError("counterfactual_mode must be CognitionCounterfactualMode")
        if self.counterfactual_mode is CognitionCounterfactualMode.DISABLED:
            object.__setattr__(self, "counterfactual_policy", None)
        elif self.counterfactual_policy is None:
            object.__setattr__(
                self,
                "counterfactual_policy",
                default_counterfactual_policy(
                    allow_provider=(
                        self.counterfactual_mode
                        is CognitionCounterfactualMode.LLM_ASSISTED
                    )
                ),
            )
        elif type(self.counterfactual_policy) is not CounterfactualPolicy:
            _LOG.error(
                "invalid_enum path=counterfactual_policy reason_code=invalid_type"
            )
            raise TypeError(
                "counterfactual_policy must be CounterfactualPolicy or None"
            )
        if type(self.communication_strategy_mode) is not (
            CognitionCommunicationStrategyMode
        ):
            _LOG.error(
                "invalid_enum path=communication_strategy_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "communication_strategy_mode must be CognitionCommunicationStrategyMode"
            )
        if self.communication_strategy_mode is (
            CognitionCommunicationStrategyMode.DISABLED
        ):
            object.__setattr__(self, "communication_strategy_policy", None)
        elif self.communication_strategy_policy is None:
            object.__setattr__(
                self,
                "communication_strategy_policy",
                default_communication_strategy_policy(),
            )
        elif type(self.communication_strategy_policy) is not (
            CommunicationStrategyPolicy
        ):
            _LOG.error(
                "invalid_enum path=communication_strategy_policy "
                "reason_code=invalid_type"
            )
            raise TypeError(
                "communication_strategy_policy must be "
                "CommunicationStrategyPolicy or None"
            )
        if type(self.reputation_mode) is not CognitionReputationMode:
            _LOG.error("invalid_enum path=reputation_mode reason_code=invalid_mode")
            raise TypeError("reputation_mode must be CognitionReputationMode")
        if self.reputation_mode is CognitionReputationMode.DISABLED:
            object.__setattr__(self, "reputation_policy", None)
        elif self.reputation_policy is None:
            object.__setattr__(self, "reputation_policy", default_reputation_policy())
        elif type(self.reputation_policy) is not ReputationFormationPolicy:
            _LOG.error("invalid_enum path=reputation_policy reason_code=invalid_type")
            raise TypeError(
                "reputation_policy must be ReputationFormationPolicy or None"
            )
        if type(self.skill_learning_mode) is not CognitionSkillLearningMode:
            _LOG.error("invalid_enum path=skill_learning_mode reason_code=invalid_mode")
            raise TypeError("skill_learning_mode must be CognitionSkillLearningMode")
        if self.skill_learning_mode is CognitionSkillLearningMode.DISABLED:
            object.__setattr__(self, "competence_belief_policy", None)
        elif self.competence_belief_policy is None:
            object.__setattr__(
                self,
                "competence_belief_policy",
                default_competence_belief_policy(),
            )
        elif type(self.competence_belief_policy) is not CompetenceBeliefPolicy:
            _LOG.error(
                "invalid_enum path=competence_belief_policy reason_code=invalid_type"
            )
            raise TypeError(
                "competence_belief_policy must be CompetenceBeliefPolicy or None"
            )
        if type(self.teaching_interaction_mode) is not CognitionTeachingInteractionMode:
            _LOG.error(
                "invalid_enum path=teaching_interaction_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "teaching_interaction_mode must be CognitionTeachingInteractionMode"
            )
        if self.teaching_interaction_mode is CognitionTeachingInteractionMode.DISABLED:
            object.__setattr__(self, "teaching_claim_policy", None)
        elif self.teaching_claim_policy is None:
            from agents.cognition.teaching import TeachingClaimPolicy

            object.__setattr__(self, "teaching_claim_policy", TeachingClaimPolicy())
        else:
            from agents.cognition.teaching import TeachingClaimPolicy

            if type(self.teaching_claim_policy) is not TeachingClaimPolicy:
                _LOG.error(
                    "invalid_enum path=teaching_claim_policy reason_code=invalid_type"
                )
                raise TypeError(
                    "teaching_claim_policy must be TeachingClaimPolicy or None"
                )
        if type(self.territorial_claim_mode) is not CognitionTerritorialClaimMode:
            _LOG.error(
                "invalid_enum path=territorial_claim_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "territorial_claim_mode must be CognitionTerritorialClaimMode"
            )
        if self.territorial_claim_mode is CognitionTerritorialClaimMode.DISABLED:
            object.__setattr__(self, "territorial_claim_policy", None)
        elif self.territorial_claim_policy is None:
            object.__setattr__(
                self,
                "territorial_claim_policy",
                default_territorial_claim_policy(),
            )
        elif type(self.territorial_claim_policy) is not TerritorialClaimPolicy:
            _LOG.error(
                "invalid_enum path=territorial_claim_policy reason_code=invalid_type"
            )
            raise TypeError(
                "territorial_claim_policy must be TerritorialClaimPolicy or None"
            )
        if type(self.borders_mode) is not CognitionBordersMode:
            _LOG.error("invalid_enum path=borders_mode reason_code=invalid_mode")
            raise TypeError("borders_mode must be CognitionBordersMode")
        if self.borders_mode is CognitionBordersMode.DISABLED:
            object.__setattr__(self, "borders_policy", None)
        elif self.borders_policy is None:
            object.__setattr__(self, "borders_policy", default_borders_policy())
        elif type(self.borders_policy) is not BordersPolicy:
            _LOG.error(
                "invalid_enum path=borders_policy reason_code=invalid_type"
            )
            raise TypeError("borders_policy must be BordersPolicy or None")
        if (
            type(self.migration_displacement_mode)
            is not CognitionMigrationDisplacementMode
        ):
            _LOG.error(
                "invalid_enum path=migration_displacement_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "migration_displacement_mode must be CognitionMigrationDisplacementMode"
            )
        if (
            self.migration_displacement_mode
            is CognitionMigrationDisplacementMode.DISABLED
        ):
            _LOG.debug("cognition_migration_displacement_mode disabled")
            object.__setattr__(self, "migration_displacement_policy", None)
        elif self.migration_displacement_policy is None:
            object.__setattr__(
                self,
                "migration_displacement_policy",
                default_migration_displacement_policy(),
            )
        elif (
            type(self.migration_displacement_policy) is not MigrationDisplacementPolicy
        ):
            _LOG.error(
                "invalid_enum path=migration_displacement_policy "
                "reason_code=invalid_type"
            )
            raise TypeError(
                "migration_displacement_policy must be MigrationDisplacementPolicy"
            )
        if type(self.group_formation_mode) is not CognitionGroupFormationMode:
            _LOG.error(
                "invalid_enum path=group_formation_mode reason_code=invalid_mode"
            )
            raise TypeError("group_formation_mode must be CognitionGroupFormationMode")
        if self.group_formation_mode is CognitionGroupFormationMode.DISABLED:
            object.__setattr__(self, "group_formation_policy", None)
        elif self.group_formation_policy is None:
            object.__setattr__(
                self,
                "group_formation_policy",
                default_group_formation_policy(),
            )
        elif type(self.group_formation_policy) is not GroupFormationPolicy:
            _LOG.error(
                "invalid_enum path=group_formation_policy reason_code=invalid_type"
            )
            raise TypeError(
                "group_formation_policy must be GroupFormationPolicy or None"
            )
        if type(self.social_norm_mode) is not CognitionSocialNormMode:
            _LOG.error("invalid_enum path=social_norm_mode reason_code=invalid_mode")
            raise TypeError("social_norm_mode must be CognitionSocialNormMode")
        if self.social_norm_mode is CognitionSocialNormMode.DISABLED:
            object.__setattr__(self, "social_norm_policy", None)
        elif self.social_norm_policy is None:
            object.__setattr__(self, "social_norm_policy", default_social_norm_policy())
        elif type(self.social_norm_policy) is not SocialNormPolicy:
            _LOG.error("invalid_enum path=social_norm_policy reason_code=invalid_type")
            raise TypeError("social_norm_policy must be SocialNormPolicy or None")
        if type(self.social_convention_mode) is not CognitionSocialConventionMode:
            _LOG.error(
                "invalid_enum path=social_convention_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "social_convention_mode must be CognitionSocialConventionMode"
            )
        if self.social_convention_mode is CognitionSocialConventionMode.DISABLED:
            object.__setattr__(self, "social_convention_policy", None)
        elif self.social_convention_policy is None:
            object.__setattr__(
                self,
                "social_convention_policy",
                default_social_convention_policy(),
            )
        elif type(self.social_convention_policy) is not SocialConventionPolicy:
            _LOG.error(
                "invalid_enum path=social_convention_policy reason_code=invalid_type"
            )
            raise TypeError(
                "social_convention_policy must be SocialConventionPolicy or None"
            )
        if type(self.artifact_interpretation_mode) is not ArtifactInterpretationMode:
            _LOG.error(
                "invalid_enum path=artifact_interpretation_mode "
                "reason_code=invalid_mode"
            )
            raise TypeError(
                "artifact_interpretation_mode must be ArtifactInterpretationMode"
            )
        if type(self.semantic_naming_mode) is not CognitionSemanticNamingMode:
            _LOG.error(
                "invalid_enum path=semantic_naming_mode reason_code=invalid_mode"
            )
            raise TypeError("semantic_naming_mode must be CognitionSemanticNamingMode")
        if self.semantic_naming_mode is CognitionSemanticNamingMode.DISABLED:
            object.__setattr__(self, "semantic_naming_policy", None)
        elif self.semantic_naming_policy is None:
            object.__setattr__(
                self,
                "semantic_naming_policy",
                default_semantic_naming_policy(),
            )
        elif type(self.semantic_naming_policy) is not SemanticNamingPolicy:
            _LOG.error(
                "invalid_enum path=semantic_naming_policy reason_code=invalid_type"
            )
            raise TypeError(
                "semantic_naming_policy must be SemanticNamingPolicy or None"
            )
        if type(self.symbolic_language_mode) is not CognitionSymbolicLanguageMode:
            _LOG.error(
                "invalid_enum path=symbolic_language_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "symbolic_language_mode must be CognitionSymbolicLanguageMode"
            )
        if self.symbolic_language_mode is CognitionSymbolicLanguageMode.DISABLED:
            object.__setattr__(self, "symbolic_language_policy", None)
        elif self.symbolic_language_policy is None:
            object.__setattr__(
                self,
                "symbolic_language_policy",
                default_symbolic_language_policy(),
            )
        elif type(self.symbolic_language_policy) is not SymbolicLanguagePolicy:
            _LOG.error(
                "invalid_enum path=symbolic_language_policy reason_code=invalid_type"
            )
            raise TypeError(
                "symbolic_language_policy must be SymbolicLanguagePolicy or None"
            )
        if type(self.translation_mode) is not CognitionTranslationMode:
            _LOG.error("invalid_enum path=translation_mode reason_code=invalid_mode")
            raise TypeError("translation_mode must be CognitionTranslationMode")
        if self.translation_mode is CognitionTranslationMode.DISABLED:
            object.__setattr__(self, "translation_policy", None)
        elif self.translation_policy is None:
            object.__setattr__(self, "translation_policy", default_translation_policy())
        elif type(self.translation_policy) is not TranslationPolicy:
            _LOG.error("invalid_enum path=translation_policy reason_code=invalid_type")
            raise TypeError("translation_policy must be TranslationPolicy or None")
        if type(self.institution_concept_mode) is not CognitionInstitutionConceptMode:
            _LOG.error(
                "invalid_enum path=institution_concept_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "institution_concept_mode must be CognitionInstitutionConceptMode"
            )
        if self.institution_concept_mode is CognitionInstitutionConceptMode.DISABLED:
            object.__setattr__(self, "institution_concept_policy", None)
        elif self.institution_concept_policy is None:
            object.__setattr__(
                self,
                "institution_concept_policy",
                default_institution_concept_policy(),
            )
        elif type(self.institution_concept_policy) is not InstitutionConceptPolicy:
            _LOG.error(
                "invalid_enum path=institution_concept_policy reason_code=invalid_type"
            )
            raise TypeError(
                "institution_concept_policy must be InstitutionConceptPolicy or None"
            )
        if type(self.office_succession_mode) is not CognitionOfficeSuccessionMode:
            _LOG.error(
                "invalid_enum path=office_succession_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "office_succession_mode must be CognitionOfficeSuccessionMode"
            )
        if self.office_succession_mode is CognitionOfficeSuccessionMode.DISABLED:
            object.__setattr__(self, "office_concept_policy", None)
        elif self.office_concept_policy is None:
            object.__setattr__(
                self,
                "office_concept_policy",
                default_office_concept_policy(),
            )
        elif type(self.office_concept_policy) is not OfficeConceptPolicy:
            _LOG.error(
                "invalid_enum path=office_concept_policy reason_code=invalid_type"
            )
            raise TypeError("office_concept_policy must be OfficeConceptPolicy or None")
        if type(self.collective_decision_mode) is not CognitionCollectiveDecisionMode:
            _LOG.error(
                "invalid_enum path=collective_decision_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "collective_decision_mode must be CognitionCollectiveDecisionMode"
            )
        if self.collective_decision_mode is CognitionCollectiveDecisionMode.DISABLED:
            object.__setattr__(self, "collective_decision_policy", None)
        elif self.collective_decision_policy is None:
            object.__setattr__(
                self,
                "collective_decision_policy",
                default_collective_decision_policy(),
            )
        elif type(self.collective_decision_policy) is not CollectiveDecisionPolicy:
            _LOG.error(
                "invalid_enum path=collective_decision_policy reason_code=invalid_type"
            )
            raise TypeError(
                "collective_decision_policy must be CollectiveDecisionPolicy or None"
            )
        if type(self.mediation_mode) is not CognitionMediationMode:
            _LOG.error("invalid_enum path=mediation_mode reason_code=invalid_mode")
            raise TypeError("mediation_mode must be CognitionMediationMode")
        if self.mediation_mode is CognitionMediationMode.DISABLED:
            object.__setattr__(self, "mediation_policy", None)
        elif self.mediation_policy is None:
            object.__setattr__(self, "mediation_policy", default_mediation_policy())
        elif type(self.mediation_policy) is not MediationPolicy:
            _LOG.error("invalid_enum path=mediation_policy reason_code=invalid_type")
            raise TypeError("mediation_policy must be MediationPolicy or None")
        if type(self.institutional_memory_mode) is not CognitionInstitutionalMemoryMode:
            _LOG.error(
                "invalid_enum path=institutional_memory_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "institutional_memory_mode must be CognitionInstitutionalMemoryMode"
            )
        if self.institutional_memory_mode is CognitionInstitutionalMemoryMode.DISABLED:
            object.__setattr__(self, "institutional_memory_policy", None)
        elif self.institutional_memory_policy is None:
            object.__setattr__(
                self,
                "institutional_memory_policy",
                default_institutional_memory_policy(),
            )
        elif type(self.institutional_memory_policy) is not InstitutionalMemoryPolicy:
            _LOG.error(
                "invalid_enum path=institutional_memory_policy reason_code=invalid_type"
            )
            raise TypeError(
                "institutional_memory_policy must be InstitutionalMemoryPolicy or None"
            )
        if type(self.institutional_decay_mode) is not (CognitionInstitutionalDecayMode):
            _LOG.error(
                "invalid_enum path=institutional_decay_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "institutional_decay_mode must be CognitionInstitutionalDecayMode"
            )
        if self.institutional_decay_mode is (CognitionInstitutionalDecayMode.DISABLED):
            object.__setattr__(self, "institutional_decay_policy", None)
        elif self.institutional_decay_policy is None:
            object.__setattr__(
                self,
                "institutional_decay_policy",
                default_institutional_decay_policy(),
            )
        elif type(self.institutional_decay_policy) is not InstitutionDecayPolicy:
            _LOG.error(
                "invalid_enum path=institutional_decay_policy reason_code=invalid_type"
            )
            raise TypeError(
                "institutional_decay_policy must be InstitutionDecayPolicy or None"
            )
        if (
            self.institutional_decay_mode
            is CognitionInstitutionalDecayMode.DETERMINISTIC
            and self.institution_concept_mode
            is not CognitionInstitutionConceptMode.DETERMINISTIC
        ):
            _LOG.error(
                "invalid_enum path=institutional_decay_mode "
                "reason_code=institutional_decay_requires_local_concepts"
            )
            raise ValueError("institutional_decay_requires_local_concepts")
        if (
            self.translation_mode is CognitionTranslationMode.DETERMINISTIC
            and self.semantic_naming_mode
            is not CognitionSemanticNamingMode.DETERMINISTIC
        ):
            _LOG.error(
                "invalid_enum path=translation_mode "
                "reason_code=translation_requires_semantic_naming"
            )
            raise ValueError("translation_requires_semantic_naming")
        if type(self.organization_concept_mode) is not CognitionOrganizationMode:
            _LOG.error(
                "invalid_enum path=organization_concept_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "organization_concept_mode must be CognitionOrganizationMode"
            )
        if self.organization_concept_mode is CognitionOrganizationMode.DISABLED:
            object.__setattr__(self, "organization_concept_policy", None)
        elif self.organization_concept_policy is None:
            object.__setattr__(
                self,
                "organization_concept_policy",
                default_organization_concept_policy(),
            )
        elif type(self.organization_concept_policy) is not OrganizationConceptPolicy:
            _LOG.error(
                "invalid_enum path=organization_concept_policy reason_code=invalid_type"
            )
            raise TypeError(
                "organization_concept_policy must be OrganizationConceptPolicy or None"
            )
        if self.organization_concept_mode is CognitionOrganizationMode.DISABLED:
            object.__setattr__(self, "organization_operation_policy", None)
        elif self.organization_operation_policy is None:
            object.__setattr__(
                self,
                "organization_operation_policy",
                default_organization_operation_policy(),
            )
        elif (
            type(self.organization_operation_policy) is not OrganizationOperationPolicy
        ):
            _LOG.error(
                "invalid_enum path=organization_operation_policy "
                "reason_code=invalid_type"
            )
            raise TypeError(
                "organization_operation_policy must be "
                "OrganizationOperationPolicy or None"
            )
        if self.organization_concept_mode is CognitionOrganizationMode.DISABLED:
            object.__setattr__(self, "organization_agency_policy", None)
        elif self.organization_agency_policy is None:
            object.__setattr__(
                self,
                "organization_agency_policy",
                default_organization_agency_policy(),
            )
        elif type(self.organization_agency_policy) is not OrganizationAgencyPolicy:
            _LOG.error(
                "invalid_enum path=organization_agency_policy reason_code=invalid_type"
            )
            raise TypeError(
                "organization_agency_policy must be OrganizationAgencyPolicy or None"
            )
        if type(self.market_institution_mode) is not CognitionMarketMode:
            _LOG.error(
                "invalid_enum path=market_institution_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "market_institution_mode must be CognitionMarketMode"
            )
        if self.market_institution_mode is CognitionMarketMode.DISABLED:
            object.__setattr__(self, "market_institution_policy", None)
        elif self.market_institution_policy is None:
            object.__setattr__(
                self,
                "market_institution_policy",
                default_market_institution_policy(),
            )
        elif type(self.market_institution_policy) is not MarketInstitutionPolicy:
            _LOG.error(
                "invalid_enum path=market_institution_policy reason_code=invalid_type"
            )
            raise TypeError(
                "market_institution_policy must be MarketInstitutionPolicy or None"
            )
        if type(self.price_expectation_mode) is not CognitionPriceMode:
            _LOG.error(
                "invalid_enum path=price_expectation_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "price_expectation_mode must be CognitionPriceMode"
            )
        if self.price_expectation_mode is CognitionPriceMode.DISABLED:
            object.__setattr__(self, "price_expectation_policy", None)
        elif self.price_expectation_policy is None:
            object.__setattr__(
                self,
                "price_expectation_policy",
                default_emergent_price_policy(),
            )
        elif type(self.price_expectation_policy) is not EmergentPricePolicy:
            _LOG.error(
                "invalid_enum path=price_expectation_policy reason_code=invalid_type"
            )
            raise TypeError(
                "price_expectation_policy must be EmergentPricePolicy or None"
            )
        if type(self.credit_relationship_mode) is not CognitionCreditMode:
            _LOG.error(
                "invalid_enum path=credit_relationship_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "credit_relationship_mode must be CognitionCreditMode"
            )
        if self.credit_relationship_mode is CognitionCreditMode.DISABLED:
            object.__setattr__(self, "credit_relationship_policy", None)
        elif self.credit_relationship_policy is None:
            object.__setattr__(
                self,
                "credit_relationship_policy",
                default_credit_relationship_policy(),
            )
        elif type(self.credit_relationship_policy) is not CreditRelationshipPolicy:
            _LOG.error(
                "invalid_enum path=credit_relationship_policy reason_code=invalid_type"
            )
            raise TypeError(
                "credit_relationship_policy must be CreditRelationshipPolicy or None"
            )
        if type(self.accounting_ledger_mode) is not CognitionAccountingLedgerMode:
            _LOG.error(
                "invalid_enum path=accounting_ledger_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "accounting_ledger_mode must be CognitionAccountingLedgerMode"
            )
        if self.accounting_ledger_mode is CognitionAccountingLedgerMode.DISABLED:
            object.__setattr__(self, "accounting_ledger_policy", None)
        elif self.accounting_ledger_policy is None:
            object.__setattr__(
                self,
                "accounting_ledger_policy",
                default_accounting_ledger_policy(),
            )
        elif type(self.accounting_ledger_policy) is not AccountingLedgerPolicy:
            _LOG.error(
                "invalid_enum path=accounting_ledger_policy reason_code=invalid_type"
            )
            raise TypeError(
                "accounting_ledger_policy must be AccountingLedgerPolicy or None"
            )
        if type(self.formal_rule_mode) is not CognitionFormalRuleMode:
            _LOG.error("invalid_enum path=formal_rule_mode reason_code=invalid_mode")
            raise TypeError("formal_rule_mode must be CognitionFormalRuleMode")
        if self.formal_rule_mode is CognitionFormalRuleMode.DISABLED:
            if self.formal_rule_policy is not None:
                _LOG.debug("cognition_formal_rule_policy_cleared")
            object.__setattr__(self, "formal_rule_policy", None)
        elif self.formal_rule_policy is None:
            object.__setattr__(self, "formal_rule_policy", default_formal_rule_policy())
        elif type(self.formal_rule_policy) is not FormalRulePolicy:
            _LOG.error("invalid_enum path=formal_rule_policy reason_code=invalid_type")
            raise TypeError("formal_rule_policy must be FormalRulePolicy or None")
        if (
            type(self.scientific_hypotheses_mode)
            is not CognitionScientificHypothesesMode
        ):
            _LOG.error(
                "invalid_enum path=scientific_hypotheses_mode "
                "reason_code=invalid_mode"
            )
            raise TypeError(
                "scientific_hypotheses_mode must be "
                "CognitionScientificHypothesesMode"
            )
        if self.scientific_hypotheses_policy != "scientific-hypotheses.v1":
            _LOG.error(
                "invalid_policy path=scientific_hypotheses_policy "
                "reason_code=unsupported_version"
            )
            raise ValueError(
                "scientific_hypotheses_policy must be scientific-hypotheses.v1"
            )
        if type(self.dispute_mode) is not CognitionDisputeMode:
            _LOG.error("invalid_enum path=dispute_mode reason_code=invalid_mode")
            raise TypeError("dispute_mode must be CognitionDisputeMode")
        if self.dispute_mode is CognitionDisputeMode.DISABLED:
            if self.dispute_policy is not None:
                _LOG.debug("cognition_dispute_policy_cleared")
            object.__setattr__(self, "dispute_policy", None)
        elif self.dispute_policy is None:
            object.__setattr__(self, "dispute_policy", default_dispute_policy())
        elif type(self.dispute_policy) is not DisputePolicy:
            _LOG.error("invalid_enum path=dispute_policy reason_code=invalid_type")
            raise TypeError("dispute_policy must be DisputePolicy or None")
        if type(self.evidence_mode) is not CognitionEvidenceMode:
            _LOG.error("invalid_enum path=evidence_mode reason_code=invalid_mode")
            raise TypeError("evidence_mode must be CognitionEvidenceMode")
        if self.evidence_mode is CognitionEvidenceMode.DISABLED:
            if self.evidence_policy is not None:
                _LOG.debug("cognition_evidence_policy_cleared")
            object.__setattr__(self, "evidence_policy", None)
        elif self.evidence_policy is None:
            object.__setattr__(self, "evidence_policy", default_evidence_policy())
        elif type(self.evidence_policy) is not EvidencePolicy:
            _LOG.error("invalid_enum path=evidence_policy reason_code=invalid_type")
            raise TypeError("evidence_policy must be EvidencePolicy or None")
        elif self.evidence_policy.version != EVIDENCE_TESTIMONY_POLICY_VERSION:
            _LOG.error(
                "invalid_policy path=evidence_policy reason_code=unsupported_version"
            )
            raise ValueError("unsupported evidence_policy version")
        if type(self.representation_mode) is not CognitionRepresentationMode:
            _LOG.error("invalid_enum path=representation_mode reason_code=invalid_mode")
            raise TypeError("representation_mode must be CognitionRepresentationMode")
        if self.representation_mode is CognitionRepresentationMode.DISABLED:
            if self.representation_policy is not None:
                _LOG.debug("cognition_representation_policy_cleared")
            object.__setattr__(self, "representation_policy", None)
        elif self.representation_policy is None:
            object.__setattr__(
                self, "representation_policy", default_representation_policy()
            )
        elif type(self.representation_policy) is not RepresentationPolicy:
            _LOG.error(
                "invalid_enum path=representation_policy reason_code=invalid_type"
            )
            raise TypeError(
                "representation_policy must be RepresentationPolicy or None"
            )
        if type(self.diplomacy_mode) is not CognitionDiplomacyMode:
            _LOG.error("invalid_enum path=diplomacy_mode reason_code=invalid_mode")
            raise TypeError("diplomacy_mode must be CognitionDiplomacyMode")
        if self.diplomacy_mode is CognitionDiplomacyMode.DISABLED:
            if self.diplomacy_policy is not None:
                _LOG.debug("cognition_diplomacy_policy_cleared")
            object.__setattr__(self, "diplomacy_policy", None)
        elif self.diplomacy_policy is None:
            object.__setattr__(self, "diplomacy_policy", default_diplomacy_policy())
        elif type(self.diplomacy_policy) is not DiplomacyPolicy:
            _LOG.error("invalid_enum path=diplomacy_policy reason_code=invalid_type")
            raise TypeError("diplomacy_policy must be DiplomacyPolicy or None")
        elif self.diplomacy_policy != default_diplomacy_policy():
            _LOG.error(
                "invalid_policy path=diplomacy_policy reason_code=mode_policy_mismatch"
            )
            raise ValueError("diplomacy_mode_policy_mismatch")
        if type(self.organized_conflict_mode) is not CognitionOrganizedConflictMode:
            _LOG.error(
                "invalid_enum path=organized_conflict_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "organized_conflict_mode must be CognitionOrganizedConflictMode"
            )
        if self.organized_conflict_mode is CognitionOrganizedConflictMode.DISABLED:
            if self.organized_conflict_policy is not None:
                _LOG.debug("cognition_organized_conflict_policy_cleared")
            object.__setattr__(self, "organized_conflict_policy", None)
        elif self.organized_conflict_policy is None:
            object.__setattr__(
                self,
                "organized_conflict_policy",
                default_organized_conflict_policy(),
            )
        elif type(self.organized_conflict_policy) is not OrganizedConflictPolicy:
            _LOG.error(
                "invalid_enum path=organized_conflict_policy reason_code=invalid_type"
            )
            raise TypeError(
                "organized_conflict_policy must be OrganizedConflictPolicy or None"
            )
        elif self.organized_conflict_policy != default_organized_conflict_policy():
            _LOG.error(
                "invalid_policy path=organized_conflict_policy "
                "reason_code=mode_policy_mismatch"
            )
            raise ValueError("organized_conflict_mode_policy_mismatch")
        if type(self.cultural_narrative_mode) is not CognitionCulturalNarrativeMode:
            _LOG.error(
                "invalid_enum path=cultural_narrative_mode reason_code=invalid_mode"
            )
            raise TypeError(
                "cultural_narrative_mode must be CognitionCulturalNarrativeMode"
            )
        if self.cultural_narrative_mode is CognitionCulturalNarrativeMode.DISABLED:
            object.__setattr__(self, "cultural_narrative_policy", None)
        elif self.cultural_narrative_policy is None:
            object.__setattr__(
                self,
                "cultural_narrative_policy",
                default_cultural_narrative_policy(),
            )
        elif not isinstance(self.cultural_narrative_policy, CulturalNarrativePolicy):
            _LOG.error(
                "invalid_enum path=cultural_narrative_policy reason_code=invalid_type"
            )
            raise TypeError(
                "cultural_narrative_policy must be CulturalNarrativePolicy or None"
            )
        if self.generational_narrative_spec_digest is not None:
            digest = self.generational_narrative_spec_digest
            if (
                not isinstance(digest, str)
                or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)
            ):
                raise TypeError(
                    "generational_narrative_spec_digest must be sha256 hex or None"
                )
        if type(self.cognitive_budget_mode) is not CognitionBudgetMode:
            _LOG.error(
                "invalid_enum path=cognitive_budget_mode reason_code=invalid_mode"
            )
            raise TypeError("cognitive_budget_mode must be CognitionBudgetMode")
        if self.cognitive_budget_mode is CognitionBudgetMode.DISABLED:
            object.__setattr__(self, "cognitive_budget_policy", None)
        elif self.cognitive_budget_policy is None:
            object.__setattr__(
                self,
                "cognitive_budget_policy",
                default_cognitive_budget_policy(),
            )
        elif type(self.cognitive_budget_policy) is not CognitiveBudgetPolicy:
            _LOG.error(
                "invalid_enum path=cognitive_budget_policy reason_code=invalid_type"
            )
            raise TypeError(
                "cognitive_budget_policy must be CognitiveBudgetPolicy or None"
            )
        if type(self.production_knowledge_mode) is not ProductionKnowledgeMode:
            _LOG.error(
                "invalid_enum path=production_knowledge_mode reason_code=invalid_mode"
            )
            raise TypeError("production_knowledge_mode must be ProductionKnowledgeMode")
        if type(self.supply_chains_active) is not bool:
            _LOG.error(
                "invalid_type path=supply_chains_active reason_code=invalid_type"
            )
            raise TypeError("supply_chains_active must be bool")
        if (
            self.reflection_policy is not None
            and type(self.reflection_policy) is not ReflectionPolicy
        ):
            raise TypeError("reflection_policy must be ReflectionPolicy or None")
        if self.memory_policy_version != MEMORY_POLICY_VERSION:
            raise ValueError("unsupported memory_policy_version")
        if self.imagination_policy_version != IMAGINATION_POLICY_VERSION:
            raise ValueError("unsupported imagination_policy_version")
        if self.mortality_appraisal_policy_version != (
            MORTALITY_APPRAISAL_POLICY_VERSION
        ):
            raise ValueError("unsupported mortality_appraisal_policy_version")
        if self.goal_management_policy_version != GOAL_MANAGEMENT_POLICY_VERSION:
            raise ValueError("unsupported goal_management_policy_version")
        if self.emotional_state_policy_version != EMOTIONAL_STATE_POLICY_VERSION:
            raise ValueError("unsupported emotional_state_policy_version")
        if self.factory_version != COGNITION_FACTORY_VERSION:
            raise ValueError("unsupported factory_version")
        if isinstance(self.drive_overrides, (set, frozenset)):
            raise TypeError("drive_overrides must be ordered")
        if isinstance(self.drive_overrides, (str, bytes)) or not isinstance(
            self.drive_overrides, Sequence
        ):
            raise TypeError("drive_overrides must be ordered")
        overrides = tuple(self.drive_overrides)
        seen: set[DriveKind] = set()
        for item in overrides:
            if type(item) is not CognitionDriveOverride:
                raise TypeError(
                    "drive_overrides entries must be CognitionDriveOverride"
                )
            if item.kind in seen:
                raise ValueError("drive_overrides kinds must be unique")
            seen.add(item.kind)
        object.__setattr__(self, "drive_overrides", overrides)
        _LOG.debug(
            "cognition_config_validated",
            extra={
                "cognition": {
                    "factory_version": self.factory_version,
                    "memory_mode": self.memory_mode.value,
                    "imagination_mode": self.imagination_mode.value,
                    "mortality_appraisal_mode": self.mortality_appraisal_mode.value,
                    "goal_management_mode": self.goal_management_mode.value,
                    "emotional_state_mode": self.emotional_state_mode.value,
                    "consolidation_mode": self.consolidation_mode.value,
                    "reflection_mode": self.reflection_mode.value,
                    "identity_mode": self.identity_mode.value,
                    "world_model_mode": self.world_model_mode.value,
                    "theory_of_mind_mode": self.theory_of_mind_mode.value,
                    "prospective_mode": self.prospective_mode.value,
                    "counterfactual_mode": self.counterfactual_mode.value,
                    "communication_strategy_mode": (
                        self.communication_strategy_mode.value
                    ),
                    "reputation_mode": self.reputation_mode.value,
                    "skill_learning_mode": self.skill_learning_mode.value,
                    "teaching_interaction_mode": self.teaching_interaction_mode.value,
                    "reflection_policy_version": (
                        None
                        if self.reflection_policy is None
                        else self.reflection_policy.version
                    ),
                    "drive_override_count": len(self.drive_overrides),
                    "status": "validated",
                }
            },
        )

    def resolve_drive_profile(self, owner_id: AgentId) -> DriveProfile:
        """Build a complete owner-scoped profile with sparse overrides applied."""
        if type(owner_id) is not AgentId:
            raise TypeError("owner_id must be AgentId")
        override_map = {item.kind: item for item in self.drive_overrides}
        dispositions: list[DriveDisposition] = []
        for kind in REQUIRED_DRIVE_KINDS:
            baseline = 0.5
            sensitivity = 0.5
            override = override_map.get(kind)
            if override is not None:
                if override.baseline is not None:
                    baseline = override.baseline
                if override.sensitivity is not None:
                    sensitivity = override.sensitivity
            dispositions.append(
                DriveDisposition(kind=kind, baseline=baseline, sensitivity=sensitivity)
            )
        return DriveProfile(owner_id=owner_id, dispositions=tuple(dispositions))

    def condition_fingerprint_material(self) -> dict[str, object]:
        """Stable, payload-free material for condition fingerprints."""
        material: dict[str, object] = {
            "consolidation_mode": self.consolidation_mode.value,
            "reflection_mode": self.reflection_mode.value,
            "drive_overrides": [
                {
                    "baseline": item.baseline,
                    "kind": item.kind.value,
                    "sensitivity": item.sensitivity,
                }
                for item in self.drive_overrides
            ],
            "factory_version": self.factory_version,
            "goal_management_mode": self.goal_management_mode.value,
            "goal_management_policy_version": self.goal_management_policy_version,
            "emotional_state_mode": self.emotional_state_mode.value,
            "emotional_state_policy_version": self.emotional_state_policy_version,
            "identity_mode": self.identity_mode.value,
            "world_model_mode": self.world_model_mode.value,
            "world_model_policy_version": (
                None
                if self.world_model_policy is None
                else self.world_model_policy.version
            ),
            "theory_of_mind_mode": self.theory_of_mind_mode.value,
            "theory_of_mind_policy_version": (
                None
                if self.theory_of_mind_policy is None
                else self.theory_of_mind_policy.version
            ),
            "epistemic_policy_version": (
                None if self.epistemic_policy is None else self.epistemic_policy.version
            ),
            "prospective_mode": self.prospective_mode.value,
            "prospective_policy_version": (
                None
                if self.prospective_policy is None
                else self.prospective_policy.version
            ),
            "counterfactual_mode": self.counterfactual_mode.value,
            "counterfactual_policy_version": (
                None
                if self.counterfactual_policy is None
                else self.counterfactual_policy.version
            ),
            "communication_strategy_mode": self.communication_strategy_mode.value,
            "generational_narrative_spec_digest": (
                self.generational_narrative_spec_digest
            ),
            "communication_strategy_policy_version": (
                None
                if self.communication_strategy_policy is None
                else self.communication_strategy_policy.version
            ),
            "reputation_mode": self.reputation_mode.value,
            "reputation_policy_version": (
                None
                if self.reputation_policy is None
                else self.reputation_policy.version
            ),
            "territorial_claim_mode": self.territorial_claim_mode.value,
            "borders_mode": self.borders_mode.value,
            "migration_displacement_mode": self.migration_displacement_mode.value,
            "group_formation_mode": self.group_formation_mode.value,
            "social_norm_mode": self.social_norm_mode.value,
            "social_convention_mode": self.social_convention_mode.value,
            "artifact_interpretation_mode": self.artifact_interpretation_mode.value,
            "semantic_naming_mode": self.semantic_naming_mode.value,
            "semantic_naming_policy_version": (
                None
                if self.semantic_naming_policy is None
                else self.semantic_naming_policy.version
            ),
            "symbolic_language_mode": self.symbolic_language_mode.value,
            "symbolic_language_policy_version": (
                None
                if self.symbolic_language_policy is None
                else self.symbolic_language_policy.version
            ),
            "translation_mode": self.translation_mode.value,
            "translation_policy_version": (
                None
                if self.translation_policy is None
                else self.translation_policy.version
            ),
            "institution_concept_mode": self.institution_concept_mode.value,
            "institution_concept_policy_version": (
                None
                if self.institution_concept_policy is None
                else self.institution_concept_policy.version
            ),
            "office_succession_mode": self.office_succession_mode.value,
            "office_concept_policy_version": (
                None
                if self.office_concept_policy is None
                else self.office_concept_policy.version
            ),
            "collective_decision_mode": self.collective_decision_mode.value,
            "collective_decision_policy_version": (
                None
                if self.collective_decision_policy is None
                else self.collective_decision_policy.version
            ),
            "mediation_mode": self.mediation_mode.value,
            "mediation_policy_version": (
                None if self.mediation_policy is None else self.mediation_policy.version
            ),
            "cultural_narrative_mode": self.cultural_narrative_mode.value,
            "cultural_narrative_policy_version": (
                None
                if self.cultural_narrative_policy is None
                else self.cultural_narrative_policy.version
            ),
            "cognitive_budget_mode": self.cognitive_budget_mode.value,
            "cognitive_budget_policy_version": (
                None
                if self.cognitive_budget_policy is None
                else self.cognitive_budget_policy.version
            ),
            "territorial_claim_policy_version": (
                None
                if self.territorial_claim_policy is None
                else self.territorial_claim_policy.version
            ),
            "borders_policy_version": (
                None if self.borders_policy is None else self.borders_policy.version
            ),
            "migration_displacement_policy_version": (
                None
                if self.migration_displacement_policy is None
                else self.migration_displacement_policy.version
            ),
            "skill_learning_mode": self.skill_learning_mode.value,
            "teaching_interaction_mode": self.teaching_interaction_mode.value,
            "competence_belief_policy_version": (
                None
                if self.competence_belief_policy is None
                else self.competence_belief_policy.version
            ),
            "imagination_mode": self.imagination_mode.value,
            "imagination_policy_version": self.imagination_policy_version,
            "memory_mode": self.memory_mode.value,
            "memory_policy_version": self.memory_policy_version,
            "mortality_appraisal_mode": self.mortality_appraisal_mode.value,
            "mortality_appraisal_policy_version": (
                self.mortality_appraisal_policy_version
            ),
        }
        if (
            self.institutional_memory_mode
            is CognitionInstitutionalMemoryMode.DETERMINISTIC
        ):
            material["institutional_memory_mode"] = self.institutional_memory_mode.value
            material["institutional_memory_policy_version"] = (
                None
                if self.institutional_memory_policy is None
                else self.institutional_memory_policy.version
            )
        if (
            self.institutional_decay_mode
            is CognitionInstitutionalDecayMode.DETERMINISTIC
        ):
            material["institutional_decay_mode"] = self.institutional_decay_mode.value
            material["institutional_decay_policy_version"] = (
                None
                if self.institutional_decay_policy is None
                else self.institutional_decay_policy.version
            )
        if self.organization_concept_mode is CognitionOrganizationMode.DETERMINISTIC:
            material["organization_concept_mode"] = self.organization_concept_mode.value
            material["organization_concept_policy_version"] = (
                ORGANIZATION_CONCEPT_POLICY_VERSION
                if self.organization_concept_policy is not None
                else None
            )
            material["organization_operation_policy_version"] = (
                ORGANIZATION_OPERATION_POLICY_VERSION
                if self.organization_operation_policy is not None
                else None
            )
            material["organization_agency_policy_version"] = (
                ORGANIZATION_AGENCY_POLICY_VERSION
                if self.organization_agency_policy is not None
                else None
            )
        if self.market_institution_mode is CognitionMarketMode.DETERMINISTIC:
            material["market_institution_mode"] = self.market_institution_mode.value
            material["market_institution_policy_version"] = (
                MARKET_INSTITUTIONS_POLICY_VERSION
                if self.market_institution_policy is not None
                else None
            )
        if self.price_expectation_mode is CognitionPriceMode.DETERMINISTIC:
            material["price_expectation_mode"] = self.price_expectation_mode.value
            material["price_expectation_policy_version"] = (
                EMERGENT_PRICES_POLICY_VERSION
                if self.price_expectation_policy is not None
                else None
            )
        if self.credit_relationship_mode is CognitionCreditMode.DETERMINISTIC:
            material["credit_relationship_mode"] = self.credit_relationship_mode.value
            material["credit_relationship_policy_version"] = (
                CREDIT_RELATIONSHIPS_POLICY_VERSION
                if self.credit_relationship_policy is not None
                else None
            )
        if self.accounting_ledger_mode is CognitionAccountingLedgerMode.DETERMINISTIC:
            material["accounting_ledger_mode"] = self.accounting_ledger_mode.value
            material["accounting_ledger_policy_version"] = (
                ACCOUNTING_LEDGERS_POLICY_VERSION
                if self.accounting_ledger_policy is not None
                else None
            )
        if self.formal_rule_mode is CognitionFormalRuleMode.DETERMINISTIC:
            material["formal_rule_mode"] = self.formal_rule_mode.value
            material["formal_rule_policy_version"] = (
                FORMAL_RULE_POLICY_VERSION
                if self.formal_rule_policy is not None
                else None
            )
        if (
            self.scientific_hypotheses_mode
            is CognitionScientificHypothesesMode.DETERMINISTIC
        ):
            material["scientific_hypotheses_mode"] = (
                self.scientific_hypotheses_mode.value
            )
            material["scientific_hypotheses_policy"] = (
                self.scientific_hypotheses_policy
            )
        if self.dispute_mode is CognitionDisputeMode.DETERMINISTIC:
            material["dispute_mode"] = self.dispute_mode.value
            material["dispute_policy_version"] = (
                DISPUTE_POLICY_VERSION if self.dispute_policy is not None else None
            )
        if self.evidence_mode is CognitionEvidenceMode.DETERMINISTIC:
            material["evidence_mode"] = self.evidence_mode.value
            material["evidence_policy_version"] = (
                EVIDENCE_TESTIMONY_POLICY_VERSION
                if self.evidence_policy is not None
                else None
            )
        if self.representation_mode is CognitionRepresentationMode.DETERMINISTIC:
            material["representation_mode"] = self.representation_mode.value
            material["representation_policy_version"] = (
                REPRESENTATION_POLICY_VERSION
                if self.representation_policy is not None
                else None
            )
        if self.diplomacy_mode is CognitionDiplomacyMode.DETERMINISTIC:
            material["diplomacy_mode"] = self.diplomacy_mode.value
            material["diplomacy_policy_version"] = (
                DIPLOMACY_POLICY_VERSION if self.diplomacy_policy is not None else None
            )
        if self.organized_conflict_mode is CognitionOrganizedConflictMode.DETERMINISTIC:
            material["organized_conflict_mode"] = self.organized_conflict_mode.value
            material["organized_conflict_policy_version"] = (
                ORGANIZED_CONFLICT_POLICY_VERSION
                if self.organized_conflict_policy is not None
                else None
            )
        return material


def production_cognition_config() -> CognitionLoopConfig:
    """Current production defaults (reconstructive + imagination + mortality)."""
    return CognitionLoopConfig()


def build_cognitive_loop(
    config: CognitionLoopConfig | None = None,
    *,
    memory: MemoryRetriever | None = None,
    futures: FutureImagination | None = None,
    motivation: MotivationEvaluator | None = None,
    goal_manager: GoalManager | None = None,
    emotional_state: EmotionalStateAppraiser | None = None,
    resolve_counterpart: object | None = None,
    pending_evidence: object | None = None,
    consolidation_selector: object | None = None,
    reflection_selector: object | None = None,
    identity_history: object | None = None,
    world_model_provider: object | None = None,
    routed_task_provider: object | None = None,
    routed_tasks: frozenset[object] = frozenset(),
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
    regional_migration_cognition_mode: str | None = None,
    regional_migration_hop_limit: int = 1,
) -> CognitiveLoop:
    """Assemble a ``CognitiveLoop`` from explicit policies.

    Optional component overrides are for tests. Production wiring selects
    memory/imagination/motivation/goal-management/emotional-state
    implementations from ``config`` modes when overrides are omitted.
    ``resolve_counterpart`` maps entity IDs to agent IDs without importing
    simulation types. ``pending_evidence`` is a shared accumulator so
    direct/communicated traces drive same-batch revisions.
    """
    resolved = config if config is not None else production_cognition_config()
    if type(resolved) is not CognitionLoopConfig:
        raise TypeError("config must be CognitionLoopConfig")

    from agents.cognition.artifacts import ArtifactInterpretationMemoryUpdateHook
    from agents.cognition.communication import (
        CommunicatedMemoryUpdateHook,
        CompositeMemoryUpdateHook,
        PendingEvidenceAccumulator,
    )
    from agents.cognition.defaults import (
        DirectSelfStateProjector,
        DirectSituationModeler,
        EmptyMemoryRetriever,
        LiteralPerceptionInterpreter,
        PresentStateImagination,
        SubjectiveRevisionHook,
    )
    from agents.cognition.deliberation import (
        CommandPlanner,
        MultiCriteriaIntentionSelector,
    )
    from agents.cognition.emotion import PassthroughEmotionalStateAppraiser
    from agents.cognition.goal_manager import (
        HierarchicalGoalManager,
        PassthroughGoalManager,
    )
    from agents.cognition.imagination import ImaginationEngine
    from agents.cognition.memory import DirectObservationMemoryUpdateHook
    from agents.cognition.motivation import MotivationAppraisal

    if memory is None:
        memory = EmptyMemoryRetriever()
        # Caller/runner injects ScopedMemoryRetriever or ReferenceMemoryRetriever.
    if futures is None:
        if resolved.imagination_mode is CognitionImaginationMode.DISABLED:
            futures = PresentStateImagination()
        else:
            futures = ImaginationEngine(
                caregiving_cognition_mode=caregiving_cognition_mode,
                care_action_policy=care_action_policy,
            )
    if motivation is None:
        motivation = MotivationAppraisal(
            mortality_appraisal_enabled=(
                resolved.mortality_appraisal_mode
                is CognitionMortalityAppraisalMode.ENABLED
            )
        )
    if goal_manager is None:
        if resolved.goal_management_mode is CognitionGoalManagementMode.PASSTHROUGH:
            goal_manager = PassthroughGoalManager()
        else:
            goal_manager = HierarchicalGoalManager()
    if emotional_state is None:
        if resolved.emotional_state_mode is CognitionEmotionalStateMode.PASSTHROUGH:
            emotional_state = PassthroughEmotionalStateAppraiser()
        else:
            from agents.cognition.emotion import EmotionalStateEngine

            emotional_state = EmotionalStateEngine()

    emotion_bias = resolved.emotional_state_mode is CognitionEmotionalStateMode.ENABLED

    pending: PendingEvidenceAccumulator
    if pending_evidence is None:
        pending = PendingEvidenceAccumulator()
    elif type(pending_evidence) is PendingEvidenceAccumulator:
        pending = pending_evidence
    else:
        raise TypeError("pending_evidence must be PendingEvidenceAccumulator")

    counterpart = None
    if resolve_counterpart is not None:
        if not callable(resolve_counterpart):
            raise TypeError("resolve_counterpart must be callable")
        counterpart = resolve_counterpart

    _LOG.debug(
        "cognitive_loop_built",
        extra={
            "cognition": {
                "factory_version": resolved.factory_version,
                "memory_mode": resolved.memory_mode.value,
                "imagination_mode": resolved.imagination_mode.value,
                "mortality_appraisal_mode": resolved.mortality_appraisal_mode.value,
                "goal_management_mode": resolved.goal_management_mode.value,
                "emotional_state_mode": resolved.emotional_state_mode.value,
                "identity_mode": resolved.identity_mode.value,
                "world_model_mode": resolved.world_model_mode.value,
                "emotion_bias": emotion_bias,
                "has_counterpart_resolver": counterpart is not None,
                "status": "built",
            }
        },
    )
    from memory.models import OfflineConsolidationPolicy

    consolidation_policy = None
    if resolved.consolidation_mode is not CognitionConsolidationMode.DISABLED:
        consolidation_policy = OfflineConsolidationPolicy(
            allow_provider=(
                resolved.consolidation_mode is CognitionConsolidationMode.LLM_ASSISTED
            )
        )
    return CognitiveLoop(
        perception=LiteralPerceptionInterpreter(),
        memory=memory,
        situation=DirectSituationModeler(emotion_bias=emotion_bias),
        self_state=DirectSelfStateProjector(
            identity_mode=resolved.identity_mode,
            identity_history=identity_history,
        ),
        goal_manager=goal_manager,
        emotional_state=emotional_state,
        futures=futures,
        motivation=motivation,
        intention=MultiCriteriaIntentionSelector(),
        planner=CommandPlanner(),
        memory_updates=CompositeMemoryUpdateHook(
            (
                DirectObservationMemoryUpdateHook(),
                CommunicatedMemoryUpdateHook(),
                ArtifactInterpretationMemoryUpdateHook(
                    mode=resolved.artifact_interpretation_mode,
                ),
                SubjectiveRevisionHook(
                    resolve_counterpart=counterpart,
                    pending=pending,
                ),
            ),
            pending=pending,
        ),
        consolidation_mode=resolved.consolidation_mode,
        consolidation_policy=consolidation_policy,
        consolidation_selector=consolidation_selector,
        reflection_mode=resolved.reflection_mode,
        reflection_policy=resolved.reflection_policy,
        reflection_selector=reflection_selector,
        identity_mode=resolved.identity_mode,
        world_model_mode=resolved.world_model_mode,
        world_model_policy=resolved.world_model_policy,
        world_model_provider=world_model_provider,
        routed_task_provider=routed_task_provider,
        routed_tasks=routed_tasks,
        theory_of_mind_mode=resolved.theory_of_mind_mode,
        theory_of_mind_policy=resolved.theory_of_mind_policy,
        epistemic_policy=resolved.epistemic_policy,
        prospective_policy=resolved.prospective_policy,
        counterfactual_mode=resolved.counterfactual_mode,
        counterfactual_policy=resolved.counterfactual_policy,
        communication_strategy_mode=resolved.communication_strategy_mode,
        communication_strategy_policy=resolved.communication_strategy_policy,
        reputation_mode=resolved.reputation_mode,
        reputation_policy=resolved.reputation_policy,
        skill_learning_mode=resolved.skill_learning_mode,
        competence_belief_policy=resolved.competence_belief_policy,
        teaching_interaction_mode=resolved.teaching_interaction_mode,
        teaching_claim_policy=resolved.teaching_claim_policy,
        caregiving_cognition_mode=caregiving_cognition_mode,
        care_action_policy=care_action_policy,
        developmental_learning_spec=developmental_learning_spec,
        developmental_stage_learning_rates=developmental_stage_learning_rates,
        mentorship_spec=mentorship_spec,
        cultural_features_spec=cultural_features_spec,
        generational_narratives_spec=generational_narratives_spec,
        durable_records_active=durable_records_active,
        knowledge_repositories_active=knowledge_repositories_active,
        possession_succession_active=possession_succession_active,
        structured_commitments_active=structured_commitments_active,
        max_open_interpretations=max_open_interpretations,
        commitment_horizon_ticks=commitment_horizon_ticks,
        subjective_valuation_active=subjective_valuation_active,
        horizon_ticks=horizon_ticks,
        max_bundle=max_bundle,
        resource_exchange_profile_active=resource_exchange_profile_active,
        acceptance_window_ticks=acceptance_window_ticks,
        collective_projects_active=collective_projects_active,
        public_goods_active=public_goods_active,
        knowledge_genealogy_spec=knowledge_genealogy_spec,
        knowledge_genealogy_seed_material=knowledge_genealogy_seed_material,
        bounded_experimentation_spec=bounded_experimentation_spec,
        measurement_enabled=measurement_enabled,
        medical_beliefs_enabled=medical_beliefs_enabled,
        commons_governance_stock_ids=commons_governance_stock_ids,
        overexploitation_inference_enabled=overexploitation_inference_enabled,
        territorial_claim_mode=resolved.territorial_claim_mode,
        territorial_claim_policy=resolved.territorial_claim_policy,
        borders_mode=resolved.borders_mode,
        borders_policy=resolved.borders_policy,
        migration_displacement_mode=resolved.migration_displacement_mode,
        migration_displacement_policy=resolved.migration_displacement_policy,
        group_formation_mode=resolved.group_formation_mode,
        group_formation_policy=resolved.group_formation_policy,
        social_norm_mode=resolved.social_norm_mode,
        social_norm_policy=resolved.social_norm_policy,
        social_convention_mode=resolved.social_convention_mode,
        social_convention_policy=resolved.social_convention_policy,
        artifact_interpretation_mode=resolved.artifact_interpretation_mode,
        semantic_naming_mode=resolved.semantic_naming_mode,
        semantic_naming_policy=resolved.semantic_naming_policy,
        symbolic_language_mode=resolved.symbolic_language_mode,
        symbolic_language_policy=resolved.symbolic_language_policy,
        translation_mode=resolved.translation_mode,
        translation_policy=resolved.translation_policy,
        institution_concept_mode=resolved.institution_concept_mode,
        institution_concept_policy=resolved.institution_concept_policy,
        office_succession_mode=resolved.office_succession_mode,
        office_concept_policy=resolved.office_concept_policy,
        collective_decision_mode=resolved.collective_decision_mode,
        collective_decision_policy=resolved.collective_decision_policy,
        mediation_mode=resolved.mediation_mode,
        mediation_policy=resolved.mediation_policy,
        institutional_memory_mode=resolved.institutional_memory_mode,
        institutional_memory_policy=resolved.institutional_memory_policy,
        institutional_decay_mode=resolved.institutional_decay_mode,
        institutional_decay_policy=resolved.institutional_decay_policy,
        organization_concept_mode=resolved.organization_concept_mode,
        organization_concept_policy=resolved.organization_concept_policy,
        organization_operation_policy=resolved.organization_operation_policy,
        organization_agency_policy=resolved.organization_agency_policy,
        market_institution_mode=resolved.market_institution_mode,
        market_institution_policy=resolved.market_institution_policy,
        price_expectation_mode=resolved.price_expectation_mode,
        price_expectation_policy=resolved.price_expectation_policy,
        credit_relationship_mode=resolved.credit_relationship_mode,
        credit_relationship_policy=resolved.credit_relationship_policy,
        accounting_ledger_mode=resolved.accounting_ledger_mode,
        accounting_ledger_policy=resolved.accounting_ledger_policy,
        formal_rule_mode=resolved.formal_rule_mode,
        formal_rule_policy=resolved.formal_rule_policy,
        scientific_hypotheses_mode=resolved.scientific_hypotheses_mode,
        dispute_mode=resolved.dispute_mode,
        dispute_policy=resolved.dispute_policy,
        evidence_mode=resolved.evidence_mode,
        evidence_policy=resolved.evidence_policy,
        representation_mode=resolved.representation_mode,
        representation_policy=resolved.representation_policy,
        diplomacy_mode=resolved.diplomacy_mode,
        diplomacy_policy=resolved.diplomacy_policy,
        organized_conflict_mode=resolved.organized_conflict_mode,
        organized_conflict_policy=resolved.organized_conflict_policy,
        cultural_narrative_mode=resolved.cultural_narrative_mode,
        cultural_narrative_policy=resolved.cultural_narrative_policy,
        cognitive_budget_mode=resolved.cognitive_budget_mode,
        cognitive_budget_policy=resolved.cognitive_budget_policy,
        production_knowledge_mode=resolved.production_knowledge_mode,
        supply_chains_active=resolved.supply_chains_active,
        regional_migration_cognition_mode=regional_migration_cognition_mode,
        regional_migration_hop_limit=regional_migration_hop_limit,
    )
