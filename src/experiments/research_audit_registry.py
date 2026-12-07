"""Trusted V4 experiment coverage and native-to-audit mappings."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Protocol

from experiments.coordinator import ExperimentAssignment
from simulation.research_audit import (
    ResearchAuditAgentArchitecture,
    ResearchAuditBuild,
    ResearchAuditDigest,
    ResearchAuditDigestList,
    ResearchAuditDisposition,
    ResearchAuditFinality,
    ResearchAuditInteger,
    ResearchAuditInterventionLineage,
    ResearchAuditModelPrompt,
    ResearchAuditOutcome,
    ResearchAuditReasonCode,
    ResearchAuditRecording,
    ResearchAuditReference,
    ResearchAuditReferenceKind,
    ResearchAuditRosterStatus,
    ResearchAuditSchemas,
    ResearchAuditSeeds,
    ResearchAuditStart,
    ResearchAuditText,
    ResearchAuditTextList,
    ResearchAuditWorkflowKind,
    ResearchAuditWorld,
    encode_research_audit_start,
    research_audit_science_input_digest,
)
from simulation.runner_models import (
    RESULT_SCHEMA_VERSION,
    RESULT_SCHEMA_VERSION_V3,
    SimulationRunnerConfig,
    SimulationRunnerResult,
)
from simulation.runner_serialization import (
    build_runner_result_document,
    encode_runner_config,
    encode_runner_result_document,
    runner_config_fingerprint,
)

__all__ = [
    "V4_EXPERIMENT_IDS",
    "ResearchAuditAttemptWriter",
    "V4ResearchAuditAdapter",
    "V4ResearchAuditRegistry",
    "build_detached_research_audit_start",
    "build_research_audit_disposition",
    "build_research_audit_start",
]

_LOG: Final[logging.Logger] = logging.getLogger("experiments.research_audit_registry")

V4_EXPERIMENT_IDS: Final[frozenset[str]] = frozenset(
    {
        "structured_commitments@1",
        "subjective_exchange@1",
        "exchange_functions@1",
        "collective_projects@1",
        "public_goods@1",
        "regional_migration@1",
        "multiple_societies@1",
        "cultural_contact@1",
        "compositional_symbols@1",
        "semantic_drift@1",
        "cross_cultural_translation@1",
        "generational_narratives@1",
        "institutionalization@1",
        "offices_succession@1",
        "collective_decisions@1",
        "mediation_opportunities@1",
        "institutional_decay@1",
        "generational_runner@1",
        "generational_comparison@1",
        "infrastructure_networks@1",
        "travel_network@1",
        "trade_networks@1",
        "market_institutions@1",
        "supply_chains@1",
        "emergent_prices@1",
        "credit_relationships@1",
        "accounting_ledgers@1",
        "economic_inequality@1",
        "social_mobility@1",
        "economic_cascades@1",
        "scientific_hypotheses@1",
        "scientific_replication@1",
        "competing_theories@1",
        "scientific_models@1",
        "scientific_institutions@1",
        "measurement_instruments@1",
        "disease_mechanics@1",
        "medical_beliefs@1",
        "commons_governance@1",
        "commons_governance_two_pools@1",
        "disasters@1",
        "model_routing@1",
    }
)

_V4_CONFIG_ATTRS: Final[tuple[str, ...]] = (
    "v4_capability_flags",
    "model_routing",
    "cognitive_lod",
    "event_driven_cognition",
    "routine_policy",
    "hierarchical_scheduler",
    "measurement_instruments",
    "disease_mechanics",
    "medical_beliefs",
    "ecological_resources",
    "overexploitation",
    "commons_governance",
    "disasters",
    "infrastructure_networks",
    "travel_network",
    "supply_chains",
    "markets_credit",
    "science",
    "epidemics",
    "economic_inequality",
    "social_mobility",
    "economic_cascades",
)


class ResearchAuditAttemptWriter(Protocol):
    """Trusted writer used by coordinator/matrix launch boundaries."""

    def begin(self, assignment: ExperimentAssignment) -> ResearchAuditStart: ...

    def finish(
        self,
        start: ResearchAuditStart,
        *,
        outcome: ResearchAuditOutcome,
        finality: ResearchAuditFinality,
        result: SimulationRunnerResult | None = None,
        reason_code: str | None = None,
        attempt_ordinal: int = 1,
    ) -> ResearchAuditDisposition: ...


@dataclass(frozen=True, slots=True)
class V4ResearchAuditAdapter:
    """One trusted adapter family for a registered V4 workflow."""

    workflow_kind: ResearchAuditWorkflowKind
    experiment_ids: frozenset[str]

    def matches(self, experiment_id: str, config: SimulationRunnerConfig) -> bool:
        return experiment_id in self.experiment_ids and _config_uses_v4(config)


class V4ResearchAuditRegistry:
    """Explicit coverage map for first-party V4 workflows."""

    def __init__(
        self,
        adapters: Sequence[V4ResearchAuditAdapter] | None = None,
    ) -> None:
        self._adapters = tuple(
            adapters
            if adapters is not None
            else (
                V4ResearchAuditAdapter(
                    workflow_kind=ResearchAuditWorkflowKind.EXPERIMENT,
                    experiment_ids=V4_EXPERIMENT_IDS,
                ),
            )
        )

    def adapter_for(
        self, experiment_id: str, config: SimulationRunnerConfig
    ) -> V4ResearchAuditAdapter | None:
        for adapter in self._adapters:
            if adapter.matches(experiment_id, config):
                return adapter
        return None

    def requires_audit(
        self, experiment_id: str, config: SimulationRunnerConfig
    ) -> bool:
        if experiment_id in V4_EXPERIMENT_IDS:
            return True
        return _config_uses_v4(config)

    def unsupported_experiment_ids(self) -> frozenset[str]:
        covered = frozenset(
            experiment_id
            for adapter in self._adapters
            for experiment_id in adapter.experiment_ids
        )
        return V4_EXPERIMENT_IDS - covered


def _config_uses_v4(config: SimulationRunnerConfig) -> bool:
    for name in _V4_CONFIG_ATTRS:
        value = getattr(config, name, None)
        if value is None or value is False:
            continue
        if name == "v4_capability_flags":
            if value.any_enabled():
                return True
            continue
        return True
    return False


def _present(value: str | None) -> ResearchAuditText:
    if value is None or not value:
        return ResearchAuditText.unavailable(ResearchAuditReasonCode.ORIGIN_UNKNOWN)
    return ResearchAuditText.present(value)


def _na(
    reason: ResearchAuditReasonCode = ResearchAuditReasonCode.NO_CAPTURE,
) -> ResearchAuditText:
    return ResearchAuditText.not_applicable(reason)


def _na_list(
    reason: ResearchAuditReasonCode = ResearchAuditReasonCode.NO_CAPTURE,
) -> ResearchAuditTextList:
    return ResearchAuditTextList.not_applicable(reason)


def _na_digest(
    reason: ResearchAuditReasonCode = ResearchAuditReasonCode.NO_CAPTURE,
) -> ResearchAuditDigest:
    return ResearchAuditDigest.not_applicable(reason)


def _na_digest_list(
    reason: ResearchAuditReasonCode = ResearchAuditReasonCode.NO_CAPTURE,
) -> ResearchAuditDigestList:
    return ResearchAuditDigestList.not_applicable(reason)


def _na_int(
    reason: ResearchAuditReasonCode = ResearchAuditReasonCode.NO_CAPTURE,
) -> ResearchAuditInteger:
    return ResearchAuditInteger.not_applicable(reason)


def _schema_bundle(config: SimulationRunnerConfig) -> ResearchAuditSchemas:
    result_schema = (
        RESULT_SCHEMA_VERSION_V3
        if config.generational_run is not None
        else RESULT_SCHEMA_VERSION
    )
    return ResearchAuditSchemas(
        runner_schema=ResearchAuditText.present(config.wire_schema_version),
        result_schema=ResearchAuditText.present(result_schema),
        replay_schema=_na(),
        codec_version=_na(),
        detached_schemas=_na_list(),
        observer_protocol=_na(),
        observer_representations=_na(),
        capture_client_build=_na(),
    )


def _world(config: SimulationRunnerConfig) -> ResearchAuditWorld:
    payload = encode_runner_config(config)
    digest = hashlib.sha256(payload).hexdigest()
    reference = ResearchAuditReference(
        reference_kind=ResearchAuditReferenceKind.RUNNER_CONFIG,
        reference_id=f"runner-config:{digest}",
        schema_version=config.wire_schema_version,
        digest=digest,
        byte_size=len(payload),
    )
    return ResearchAuditWorld(
        runner_config_schema=ResearchAuditText.present(config.wire_schema_version),
        runner_config_digest=ResearchAuditDigest.present(digest),
        runner_config_reference=reference,
        world_config_digest=ResearchAuditDigest.present(digest),
        world_config_reference=reference,
    )


def _seeds(assignment: ExperimentAssignment) -> ResearchAuditSeeds:
    config = assignment.runner_config
    stochastic = getattr(config.stochastic_identity, "value", None)
    if not isinstance(stochastic, str) or not stochastic:
        stochastic = None
    return ResearchAuditSeeds(
        root_seed=ResearchAuditInteger.present(config.seed),
        study_seed=ResearchAuditInteger.present(config.seed),
        arm_seed=ResearchAuditInteger.present(assignment.seed),
        replicate_seed=ResearchAuditInteger.present(assignment.replicate_index),
        effective_stochastic_identity=_present(stochastic),
        effective_comparison_identity=_present(runner_config_fingerprint(config)),
        stream_namespaces=_na_list(),
        derivation_version=ResearchAuditText.present(config.derivation_version),
        prefix_identity=_na(ResearchAuditReasonCode.NO_INTERVENTION),
        branch_identity=_na(ResearchAuditReasonCode.NO_INTERVENTION),
        agent_initialization_origin=_present(
            None
            if config.new_agent_initialization is None
            else config.new_agent_initialization.species_defaults_id
        ),
    )


def _architecture(config: SimulationRunnerConfig) -> ResearchAuditAgentArchitecture:
    modes = tuple(
        f"{agent.agent_id.value}:memory={agent.cognition.memory_mode.value}"
        f":reflection={agent.cognition.reflection_mode.value}"
        for agent in config.agents
    )
    capabilities = (
        tuple(f"v2:{name}" for name in config.capability_flags.enabled_names())
        + tuple(f"v3:{name}" for name in config.v3_capability_flags.enabled_names())
        + tuple(f"v4:{name}" for name in config.v4_capability_flags.enabled_names())
    )
    return ResearchAuditAgentArchitecture(
        named_variant=_na(),
        founder_strategies=ResearchAuditTextList.present(
            tuple(
                f"{agent.agent_id.value}:{agent.cognition.policy_version}"
                for agent in config.agents
            )
        ),
        per_agent_modes=ResearchAuditTextList.present(modes),
        capability_config=(
            ResearchAuditTextList.present(capabilities) if capabilities else _na_list()
        ),
        initialization_profile=_present(
            None
            if config.new_agent_initialization is None
            else config.new_agent_initialization.species_defaults_id
        ),
        scheduler_policy=_present(
            None if config.hierarchical_scheduler is None else "hierarchical"
        ),
        routing_policy=_present(
            None if config.model_routing is None else "model-routing.v1"
        ),
        implementation_ids=_na_list(),
    )


def _model_prompt(config: SimulationRunnerConfig) -> ResearchAuditModelPrompt:
    provider = config.provider
    options_identity = research_audit_science_input_digest(
        {
            "temperature": provider.temperature,
            "top_p": provider.top_p,
            "provider_seed": provider.provider_seed,
            "max_output_tokens": provider.max_output_tokens,
            "stop_sequences": provider.stop_sequences,
            "structured_output_mode": provider.structured_output_mode.value,
        }
    )
    task_routes = (
        ()
        if config.model_routing is None
        else tuple(
            f"{task.value}:{model}" for task, model in config.model_routing.models
        )
    )
    return ResearchAuditModelPrompt(
        adapter=ResearchAuditText.present(provider.adapter_kind.value),
        provider=ResearchAuditText.present(provider.adapter_kind.value),
        model=_present(provider.model),
        task_routes=(
            ResearchAuditTextList.present(task_routes) if task_routes else _na_list()
        ),
        effective_options_identity=ResearchAuditText.present(options_identity),
        prompt_ids=_na_list(),
        prompt_versions=_na_list(),
        prompt_digests=_na_digest_list(),
        declared_coverage=_present(provider.recording_policy.value),
        observed_coverage=_na(),
    )


def _recording(config: SimulationRunnerConfig) -> ResearchAuditRecording:
    return ResearchAuditRecording(
        mode=ResearchAuditText.present(config.provider.recording_policy.value),
        outcomes=_na_list(),
        declared_coverage=ResearchAuditText.present(
            config.provider.recording_policy.value
        ),
        observed_coverage=_na(),
    )


def _interventions() -> ResearchAuditInterventionLineage:
    return ResearchAuditInterventionLineage(
        parent_run=_na(ResearchAuditReasonCode.NO_INTERVENTION),
        control_unit_id=_na(ResearchAuditReasonCode.NO_INTERVENTION),
        treatment_unit_ids=ResearchAuditTextList.not_applicable(
            ResearchAuditReasonCode.NO_INTERVENTION
        ),
        fork_boundary=_na_int(ResearchAuditReasonCode.NO_INTERVENTION),
        fork_hash=_na_digest(ResearchAuditReasonCode.NO_INTERVENTION),
        native_fingerprint=_na_digest(ResearchAuditReasonCode.NO_INTERVENTION),
    )


def build_research_audit_start(
    assignment: ExperimentAssignment,
    *,
    build: ResearchAuditBuild,
    workflow_kind: ResearchAuditWorkflowKind = ResearchAuditWorkflowKind.EXPERIMENT,
    plan_id: str = "v4-66-research-reproducibility-ui",
    fixture_id: str = "catalog",
    fixture_version: str = "1",
    native_execution_id: str | None = None,
    unit_id: str | None = None,
    roster_status: ResearchAuditRosterStatus = ResearchAuditRosterStatus.PLANNED,
) -> ResearchAuditStart:

    config = assignment.runner_config
    execution = native_execution_id or (
        f"{assignment.experiment_id}/{assignment.condition_id}"
        f"/s{assignment.seed_ordinal}/r{assignment.replicate_index}"
    )
    unit = unit_id or (
        f"{assignment.condition_id}:s{assignment.seed_ordinal}"
        f":r{assignment.replicate_index}"
    )
    payload = encode_runner_config(config)
    return ResearchAuditStart(
        schema_version="research-audit-start-v1",
        run_id=assignment.run_id.value,
        workflow_kind=workflow_kind,
        experiment_id=assignment.experiment_id,
        native_execution_id=execution,
        unit_id=unit,
        roster_status=roster_status,
        plan_id=ResearchAuditText.present(plan_id),
        fixture_id=ResearchAuditText.present(fixture_id),
        fixture_version=ResearchAuditText.present(fixture_version),
        build=build,
        schemas=_schema_bundle(config),
        world=_world(config),
        seeds=_seeds(assignment),
        architecture=_architecture(config),
        model_prompt=_model_prompt(config),
        recording=_recording(config),
        interventions=_interventions(),
        science_input_digest=ResearchAuditDigest.present(
            hashlib.sha256(payload).hexdigest()
        ),
    )


def build_detached_research_audit_start(
    *,
    run_id: str,
    experiment_id: str,
    native_execution_id: str,
    unit_id: str,
    workflow_kind: ResearchAuditWorkflowKind,
    build: ResearchAuditBuild,
    plan_id: str = "v4-66-research-reproducibility-ui",
    fixture_id: str = "detached",
    fixture_version: str = "1",
    roster_status: ResearchAuditRosterStatus = ResearchAuditRosterStatus.PLANNED,
) -> ResearchAuditStart:
    """Build a start for a detached report with explicit provenance gaps."""

    unavailable = ResearchAuditText.unavailable(ResearchAuditReasonCode.ORIGIN_UNKNOWN)
    unavailable_list = ResearchAuditTextList.unavailable(
        ResearchAuditReasonCode.ORIGIN_UNKNOWN
    )
    unavailable_digest = ResearchAuditDigest.unavailable(
        ResearchAuditReasonCode.ORIGIN_UNKNOWN
    )
    return ResearchAuditStart(
        schema_version="research-audit-start-v1",
        run_id=run_id,
        workflow_kind=workflow_kind,
        experiment_id=experiment_id,
        native_execution_id=native_execution_id,
        unit_id=unit_id,
        roster_status=roster_status,
        plan_id=ResearchAuditText.present(plan_id),
        fixture_id=ResearchAuditText.present(fixture_id),
        fixture_version=ResearchAuditText.present(fixture_version),
        build=build,
        schemas=ResearchAuditSchemas(
            runner_schema=unavailable,
            result_schema=unavailable,
            replay_schema=unavailable,
            codec_version=unavailable,
            detached_schemas=unavailable_list,
            observer_protocol=unavailable,
            observer_representations=unavailable,
            capture_client_build=unavailable,
        ),
        world=ResearchAuditWorld(
            runner_config_schema=unavailable,
            runner_config_digest=unavailable_digest,
        ),
        seeds=ResearchAuditSeeds(
            root_seed=ResearchAuditInteger.unavailable(
                ResearchAuditReasonCode.ORIGIN_UNKNOWN
            ),
            study_seed=ResearchAuditInteger.unavailable(
                ResearchAuditReasonCode.ORIGIN_UNKNOWN
            ),
            arm_seed=ResearchAuditInteger.unavailable(
                ResearchAuditReasonCode.ORIGIN_UNKNOWN
            ),
            replicate_seed=ResearchAuditInteger.unavailable(
                ResearchAuditReasonCode.ORIGIN_UNKNOWN
            ),
            effective_stochastic_identity=unavailable,
            effective_comparison_identity=unavailable,
            stream_namespaces=unavailable_list,
            derivation_version=unavailable,
            prefix_identity=unavailable,
            branch_identity=unavailable,
            agent_initialization_origin=unavailable,
        ),
        architecture=ResearchAuditAgentArchitecture(
            named_variant=unavailable,
            founder_strategies=unavailable_list,
            per_agent_modes=unavailable_list,
            capability_config=unavailable_list,
            initialization_profile=unavailable,
            scheduler_policy=unavailable,
            routing_policy=unavailable,
            implementation_ids=unavailable_list,
        ),
        model_prompt=ResearchAuditModelPrompt(
            adapter=unavailable,
            provider=unavailable,
            model=unavailable,
            task_routes=unavailable_list,
            effective_options_identity=unavailable,
            prompt_ids=unavailable_list,
            prompt_versions=unavailable_list,
            prompt_digests=ResearchAuditDigestList.unavailable(
                ResearchAuditReasonCode.ORIGIN_UNKNOWN
            ),
            declared_coverage=unavailable,
            observed_coverage=unavailable,
        ),
        recording=ResearchAuditRecording(
            mode=unavailable,
            outcomes=unavailable_list,
            declared_coverage=unavailable,
            observed_coverage=unavailable,
        ),
        interventions=_interventions(),
        science_input_digest=unavailable_digest,
    )


def build_research_audit_disposition(
    start: ResearchAuditStart,
    *,
    config: SimulationRunnerConfig,
    outcome: ResearchAuditOutcome,
    finality: ResearchAuditFinality,
    result: SimulationRunnerResult | None = None,
    reason_code: str | None = None,
    attempt_ordinal: int = 1,
    coverage: str | None = None,
) -> ResearchAuditDisposition:
    """Map one native attempt outcome into an immutable disposition."""

    artifacts: list[ResearchAuditReference] = []
    result_reference: ResearchAuditReference | None = None
    finalized_anchor = _na_int(ResearchAuditReasonCode.INTERRUPTED)
    if result is not None:
        document = build_runner_result_document(
            result=result,
            config=config,
        )
        payload = encode_runner_result_document(document)
        digest = hashlib.sha256(payload).hexdigest()
        result_reference = ResearchAuditReference(
            reference_kind=ResearchAuditReferenceKind.RESULT,
            reference_id=f"result:{digest}",
            schema_version=document.schema_version,
            digest=digest,
            byte_size=len(payload),
        )
        artifacts.append(result_reference)
        finalized_anchor = ResearchAuditInteger.present(result.ticks_committed)
    reason = (
        ResearchAuditText.not_applicable(ResearchAuditReasonCode.NO_CAPTURE)
        if reason_code is None
        else ResearchAuditText.present(reason_code)
    )
    if coverage is not None:
        coverage_value = ResearchAuditText.present(coverage)
    elif result is not None:
        coverage_value = ResearchAuditText.present("complete")
    else:
        coverage_value = ResearchAuditText.unavailable(
            ResearchAuditReasonCode.INTERRUPTED
        )
    return ResearchAuditDisposition(
        schema_version="research-audit-disposition-v1",
        start_digest=hashlib.sha256(encode_research_audit_start(start)).hexdigest(),
        run_id=start.run_id,
        workflow_kind=start.workflow_kind,
        experiment_id=start.experiment_id,
        native_execution_id=start.native_execution_id,
        unit_id=start.unit_id,
        native_attempt_ordinal=attempt_ordinal,
        outcome=outcome,
        finality=finality,
        selected_schemas=start.schemas,
        coverage=coverage_value,
        finalized_anchor=finalized_anchor,
        model_prompt=start.model_prompt,
        recording=start.recording,
        native_artifacts=tuple(artifacts),
        result_reference=result_reference,
        reason_code=reason,
    )


_LOG.debug("v4_research_audit_registry_loaded experiments=%s", len(V4_EXPERIMENT_IDS))
