"""Versioned inspection, debug, and metric read endpoints."""

from __future__ import annotations

import base64
import time

from fastapi import APIRouter, Depends, Query, Request, Response

from api.dependencies import (
    get_inspection_service,
    get_metric_read_service,
    get_settings,
    get_simulation_manager,
)
from api.errors import bad_request
from api.schemas import (
    AgentSymptomCueOut,
    AgentVisibleOut,
    AvailabilityOut,
    CulturalNarrativesProjectionOut,
    EmotionalStateProjectionOut,
    EmotionIntensityOut,
    EventCursorIn,
    EventPageOut,
    EventSummaryOut,
    ExperimentalStateOut,
    GenerationalNarrativeItemSummaryOut,
    GenerationalNarrativesProjectionOut,
    GoalsProjectionOut,
    GoalSummaryOut,
    GroupFormationProjectionOut,
    LedgerItemSummaryOut,
    MetricCatalogItemOut,
    MetricCatalogOut,
    MetricDocumentOut,
    ObjectiveWorldOut,
    RunListOut,
    SelfModelProjectionOut,
    SocialConventionsProjectionOut,
    SocialNormsProjectionOut,
    SubjectiveClaimsOut,
    SubjectiveGraphSummaryOut,
    SubjectivePageOut,
    TerritorialClaimHeadOut,
    TheoryOfMindProjectionOut,
)
from api.security import ApiCapability, require_http_capability
from api.services import InspectionService, MetricReadService
from api.simulation_manager import SimulationManager
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from simulation.inspection import subjective_claims_document
from simulation.run_control import AgentRuntimeCheckpoint
from simulation.subjective_projections import (
    project_cultural_narratives,
    project_emotional_state,
    project_generational_narratives,
    project_goals,
    project_group_formation,
    project_self_model,
    project_social_conventions,
    project_social_norms,
    project_theory_of_mind,
)

router = APIRouter(prefix="/v1/simulations", tags=["inspection"])
# Inspect-scoped discovery (not control-plane). Avoids colliding with
# GET /v1/simulations which remains simulation_control-only.
research_router = APIRouter(prefix="/v1/research", tags=["research"])
_LOGGER = get_logger("api.routes.inspection")


def _inspect(request: Request, settings: Settings = Depends(get_settings)) -> None:
    require_http_capability(
        request, settings, capability=ApiCapability.OBJECTIVE_INSPECTION
    )


@research_router.get("/runs", response_model=RunListOut)
async def list_runs_for_inspection(
    request: Request,
    _: None = Depends(_inspect),
    manager: SimulationManager = Depends(get_simulation_manager),
    settings: Settings = Depends(get_settings),
    after: str | None = Query(default=None, max_length=128),
    limit: int | None = Query(default=None, ge=1, le=1000),
) -> RunListOut:
    """Read-only run index for Research UI (objective_inspection).

    Reuses the same ``list_runs`` port / ``RunListOut`` envelope as control
    ``GET /v1/simulations``. Does not create, configure, tick, or stop runs.
    """
    started = time.perf_counter()
    page_limit = limit if limit is not None else settings.api_max_page_size
    if page_limit > settings.api_max_page_size:
        raise bad_request(code="limit_exceeds_maximum")
    result = await manager.list_runs(after_run_id=after, limit=page_limit)
    _LOGGER.info(
        "route_inspect_run_list",
        route_template="GET /v1/research/runs",
        status=200,
        count=result.count,
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return result


def _agent_visible(
    request: Request, settings: Settings = Depends(get_settings)
) -> None:
    require_http_capability(request, settings, capability=ApiCapability.AGENT_VISIBLE)


def _debug(request: Request, settings: Settings = Depends(get_settings)) -> None:
    require_http_capability(
        request, settings, capability=ApiCapability.SUBJECTIVE_DEBUG
    )


def _owner_checkpoint(
    request: Request, run_id: str, owner_id: str
) -> AgentRuntimeCheckpoint | None:
    manager = getattr(request.app.state, "simulation_manager", None)
    checkpoint = None
    if manager is not None and hasattr(manager, "owner_runtime_checkpoint"):
        checkpoint = manager.owner_runtime_checkpoint(run_id, owner_id)
    if type(checkpoint) is AgentRuntimeCheckpoint:
        return checkpoint
    return None


def _ledger_items(items: tuple[object, ...]) -> tuple[LedgerItemSummaryOut, ...]:
    out: list[LedgerItemSummaryOut] = []
    for item in items:
        out.append(
            LedgerItemSummaryOut(
                item_id=str(getattr(item, "item_id", "")),
                kind_code=str(getattr(item, "kind_code", "")),
                status=getattr(item, "status", None),
                strength=getattr(item, "strength", None),
                target_id=getattr(item, "target_id", None),
                evidence_count=int(getattr(item, "evidence_count", 0)),
            )
        )
    return tuple(out)


@router.get("/{run_id}/world", response_model=ObjectiveWorldOut)
async def get_objective_world(
    run_id: str,
    request: Request,
    _: None = Depends(_inspect),
    service: InspectionService = Depends(get_inspection_service),
) -> ObjectiveWorldOut:
    started = time.perf_counter()
    result = await service.objective_world(run_id)
    _LOGGER.info(
        "route_objective_world",
        route_template="GET /v1/simulations/{run_id}/world",
        status=200,
        run_id=run_id,
        availability=result.availability.value,
        duration_ms=round((time.perf_counter() - started) * 1000, 3),
    )
    return result


@router.get("/{run_id}/events", response_model=EventPageOut)
async def list_events(
    run_id: str,
    request: Request,
    _: None = Depends(_inspect),
    service: InspectionService = Depends(get_inspection_service),
    settings: Settings = Depends(get_settings),
    after_tick: int | None = Query(default=None, ge=0),
    after_sequence: int | None = Query(default=None, ge=0),
    limit: int | None = Query(default=None, ge=1, le=1000),
) -> EventPageOut:
    page_limit = limit if limit is not None else settings.api_max_page_size
    if page_limit > settings.api_max_page_size:
        raise bad_request(code="limit_exceeds_maximum")
    after: EventCursorIn | None = None
    if after_tick is not None or after_sequence is not None:
        if after_tick is None or after_sequence is None:
            raise bad_request(code="incomplete_event_cursor")
        after = EventCursorIn(tick=after_tick, sequence=after_sequence)
    result = await service.events_page(run_id, after=after, limit=page_limit)
    _LOGGER.info(
        "route_events",
        route_template="GET /v1/simulations/{run_id}/events",
        status=200,
        run_id=run_id,
        count=result.count,
        availability=result.availability.value,
    )
    return result


@router.get("/{run_id}/agents/{agent_id}/observation", response_model=AgentVisibleOut)
async def get_agent_observation(
    run_id: str,
    agent_id: str,
    request: Request,
    _: None = Depends(_agent_visible),
    service: InspectionService = Depends(get_inspection_service),
) -> AgentVisibleOut:
    result = await service.agent_visible(run_id, agent_id)
    _LOGGER.info(
        "route_agent_visible",
        route_template="GET /v1/simulations/{run_id}/agents/{agent_id}/observation",
        status=200,
        run_id=run_id,
        availability=result.availability.value,
    )
    return result


@router.get(
    "/{run_id}/agents/{agent_id}/observation/symptom-cue",
    response_model=AgentSymptomCueOut,
)
async def get_agent_symptom_cue(
    run_id: str,
    agent_id: str,
    request: Request,
    response: Response,
    tick: int = Query(ge=0),
    _: None = Depends(_agent_visible),
    service: InspectionService = Depends(get_inspection_service),
) -> AgentSymptomCueOut:
    del request
    response.headers["Cache-Control"] = "no-store"
    result = await service.agent_symptom_cue(run_id, agent_id, tick=tick)
    _LOGGER.info(
        "route_agent_symptom_cue",
        route_template=(
            "GET /v1/simulations/{run_id}/agents/{agent_id}/observation/symptom-cue"
        ),
        status=200,
        run_id=run_id,
        tick=tick,
        availability=result.availability.value,
        has_cue=result.symptom_cue is not None,
    )
    return result


@router.get("/{run_id}/experimental", response_model=ExperimentalStateOut)
async def get_experimental_state(
    run_id: str,
    request: Request,
    _: None = Depends(_inspect),
    service: InspectionService = Depends(get_inspection_service),
) -> ExperimentalStateOut:
    result = await service.experimental_state(run_id)
    _LOGGER.info(
        "route_experimental",
        route_template="GET /v1/simulations/{run_id}/experimental",
        status=200,
        run_id=run_id,
        availability=result.availability.value,
    )
    return result


@router.get(
    "/{run_id}/owners/{owner_id}/memories",
    response_model=SubjectivePageOut,
)
async def list_owner_memories(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
    service: InspectionService = Depends(get_inspection_service),
    settings: Settings = Depends(get_settings),
    after: str | None = Query(default=None, max_length=256),
    limit: int | None = Query(default=None, ge=1, le=1000),
) -> SubjectivePageOut:
    page_limit = limit if limit is not None else settings.api_max_page_size
    result = await service.subjective_page(
        run_id, owner_id, kind="memories", after=after, limit=page_limit
    )
    _LOGGER.info(
        "route_debug_memories",
        route_template="GET /v1/simulations/{run_id}/owners/{owner_id}/memories",
        status=200,
        run_id=run_id,
        count=result.item_count,
    )
    return result


@router.get(
    "/{run_id}/owners/{owner_id}/beliefs",
    response_model=SubjectivePageOut,
)
async def list_owner_beliefs(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
    service: InspectionService = Depends(get_inspection_service),
    settings: Settings = Depends(get_settings),
    after: str | None = Query(default=None, max_length=256),
    limit: int | None = Query(default=None, ge=1, le=1000),
) -> SubjectivePageOut:
    page_limit = limit if limit is not None else settings.api_max_page_size
    result = await service.subjective_page(
        run_id, owner_id, kind="beliefs", after=after, limit=page_limit
    )
    _LOGGER.info(
        "route_debug_beliefs",
        route_template="GET /v1/simulations/{run_id}/owners/{owner_id}/beliefs",
        status=200,
        run_id=run_id,
        count=result.item_count,
    )
    return result


@router.get(
    "/{run_id}/owners/{owner_id}/relationships",
    response_model=SubjectivePageOut,
)
async def list_owner_relationships(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
    service: InspectionService = Depends(get_inspection_service),
    settings: Settings = Depends(get_settings),
    after: str | None = Query(default=None, max_length=256),
    limit: int | None = Query(default=None, ge=1, le=1000),
) -> SubjectivePageOut:
    page_limit = limit if limit is not None else settings.api_max_page_size
    result = await service.subjective_page(
        run_id, owner_id, kind="relationships", after=after, limit=page_limit
    )
    _LOGGER.info(
        "route_debug_relationships",
        route_template="GET /v1/simulations/{run_id}/owners/{owner_id}/relationships",
        status=200,
        run_id=run_id,
        count=result.item_count,
    )
    return result


@router.get(
    "/{run_id}/owners/{owner_id}/territorial-claims",
    response_model=SubjectiveClaimsOut,
)
async def list_territorial_claims(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> SubjectiveClaimsOut:
    manager = getattr(request.app.state, "simulation_manager", None)
    checkpoint = None
    if manager is not None and hasattr(manager, "owner_runtime_checkpoint"):
        checkpoint = manager.owner_runtime_checkpoint(run_id, owner_id)
    typed = checkpoint if type(checkpoint) is AgentRuntimeCheckpoint else None
    document = subjective_claims_document(owner_id, typed)
    _LOGGER.info(
        "route_territorial_claims",
        route_template=(
            "GET /v1/simulations/{run_id}/owners/{owner_id}/territorial-claims"
        ),
        status=200,
        run_id=run_id,
        heads=len(document.heads),
    )
    return SubjectiveClaimsOut(
        owner_id=document.owner_id,
        heads=tuple(
            TerritorialClaimHeadOut(
                owner_id=head.owner_id,
                target_kind=head.target_kind,
                target_entity_id=head.target_entity_id,
                strength=head.strength,
            )
            for head in document.heads
        ),
    )


@router.get(
    "/{run_id}/owners/{owner_id}/goals",
    response_model=GoalsProjectionOut,
)
async def get_owner_goals(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> GoalsProjectionOut:
    document = project_goals(owner_id, _owner_checkpoint(request, run_id, owner_id))
    _LOGGER.info(
        "route_owner_goals",
        route_template="GET /v1/simulations/{run_id}/owners/{owner_id}/goals",
        status=200,
        run_id=run_id,
        heads=document.head_count,
    )
    return GoalsProjectionOut(
        owner_id=document.owner_id,
        availability=AvailabilityOut(document.availability),
        head_count=document.head_count,
        items=tuple(
            GoalSummaryOut(
                goal_id=item.goal_id,
                status=item.status,
                horizon=item.horizon,
                priority=item.priority,
                confidence=item.confidence,
                created_tick=item.created_tick,
                parent_goal_id=item.parent_goal_id,
                dependency_count=item.dependency_count,
            )
            for item in document.items
        ),
    )


@router.get(
    "/{run_id}/owners/{owner_id}/emotional-state",
    response_model=EmotionalStateProjectionOut,
)
async def get_owner_emotional_state(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> EmotionalStateProjectionOut:
    document = project_emotional_state(
        owner_id, _owner_checkpoint(request, run_id, owner_id)
    )
    _LOGGER.info(
        "route_owner_emotional_state",
        route_template=(
            "GET /v1/simulations/{run_id}/owners/{owner_id}/emotional-state"
        ),
        status=200,
        run_id=run_id,
        heads=document.head_count,
    )
    return EmotionalStateProjectionOut(
        owner_id=document.owner_id,
        availability=AvailabilityOut(document.availability),
        tick=document.tick,
        last_update_tick=document.last_update_tick,
        policy_version=document.policy_version,
        head_count=document.head_count,
        intensities=tuple(
            EmotionIntensityOut(kind=item.kind, intensity=item.intensity)
            for item in document.intensities
        ),
    )


@router.get(
    "/{run_id}/owners/{owner_id}/self-model",
    response_model=SelfModelProjectionOut,
)
async def get_owner_self_model(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> SelfModelProjectionOut:
    document = project_self_model(
        owner_id, _owner_checkpoint(request, run_id, owner_id)
    )
    _LOGGER.info(
        "route_owner_self_model",
        route_template="GET /v1/simulations/{run_id}/owners/{owner_id}/self-model",
        status=200,
        run_id=run_id,
        heads=document.goal_count,
    )
    return SelfModelProjectionOut(
        owner_id=document.owner_id,
        availability=AvailabilityOut(document.availability),
        identity_tick=document.identity_tick,
        identity_operation_count=document.identity_operation_count,
        goal_count=document.goal_count,
        goal_ids=document.goal_ids,
        note=document.note,
    )


@router.get(
    "/{run_id}/owners/{owner_id}/theory-of-mind",
    response_model=TheoryOfMindProjectionOut,
)
async def get_owner_theory_of_mind(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> TheoryOfMindProjectionOut:
    document = project_theory_of_mind(
        owner_id, _owner_checkpoint(request, run_id, owner_id)
    )
    _LOGGER.info(
        "route_owner_theory_of_mind",
        route_template=(
            "GET /v1/simulations/{run_id}/owners/{owner_id}/theory-of-mind"
        ),
        status=200,
        run_id=run_id,
        heads=document.head_count,
    )
    return TheoryOfMindProjectionOut(
        owner_id=document.owner_id,
        availability=AvailabilityOut(document.availability),
        head_count=document.head_count,
        items=_ledger_items(document.items),
    )


@router.get(
    "/{run_id}/owners/{owner_id}/group-formation",
    response_model=GroupFormationProjectionOut,
)
async def get_owner_group_formation(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> GroupFormationProjectionOut:
    document = project_group_formation(
        owner_id, _owner_checkpoint(request, run_id, owner_id)
    )
    _LOGGER.info(
        "route_owner_group_formation",
        route_template=(
            "GET /v1/simulations/{run_id}/owners/{owner_id}/group-formation"
        ),
        status=200,
        run_id=run_id,
        heads=document.head_count,
    )
    return GroupFormationProjectionOut(
        owner_id=document.owner_id,
        availability=AvailabilityOut(document.availability),
        head_count=document.head_count,
        concept_count=document.concept_count,
        items=_ledger_items(document.items),
    )


@router.get(
    "/{run_id}/owners/{owner_id}/social-norms",
    response_model=SocialNormsProjectionOut,
)
async def get_owner_social_norms(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> SocialNormsProjectionOut:
    document = project_social_norms(
        owner_id, _owner_checkpoint(request, run_id, owner_id)
    )
    _LOGGER.info(
        "route_owner_social_norms",
        route_template=("GET /v1/simulations/{run_id}/owners/{owner_id}/social-norms"),
        status=200,
        run_id=run_id,
        heads=document.head_count,
    )
    return SocialNormsProjectionOut(
        owner_id=document.owner_id,
        availability=AvailabilityOut(document.availability),
        head_count=document.head_count,
        items=_ledger_items(document.items),
    )


@router.get(
    "/{run_id}/owners/{owner_id}/social-conventions",
    response_model=SocialConventionsProjectionOut,
)
async def get_owner_social_conventions(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> SocialConventionsProjectionOut:
    document = project_social_conventions(
        owner_id, _owner_checkpoint(request, run_id, owner_id)
    )
    _LOGGER.info(
        "route_owner_social_conventions",
        route_template=(
            "GET /v1/simulations/{run_id}/owners/{owner_id}/social-conventions"
        ),
        status=200,
        run_id=run_id,
        heads=document.head_count,
    )
    return SocialConventionsProjectionOut(
        owner_id=document.owner_id,
        availability=AvailabilityOut(document.availability),
        head_count=document.head_count,
        items=_ledger_items(document.items),
    )


@router.get(
    "/{run_id}/owners/{owner_id}/cultural-narratives",
    response_model=CulturalNarrativesProjectionOut,
)
async def get_owner_cultural_narratives(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> CulturalNarrativesProjectionOut:
    document = project_cultural_narratives(
        owner_id, _owner_checkpoint(request, run_id, owner_id)
    )
    _LOGGER.info(
        "route_owner_cultural_narratives",
        route_template=(
            "GET /v1/simulations/{run_id}/owners/{owner_id}/cultural-narratives"
        ),
        status=200,
        run_id=run_id,
        heads=document.head_count,
    )
    return CulturalNarrativesProjectionOut(
        owner_id=document.owner_id,
        availability=AvailabilityOut(document.availability),
        head_count=document.head_count,
        items=_ledger_items(document.items),
    )


@router.get(
    "/{run_id}/owners/{owner_id}/cultural-narratives/generational",
    response_model=GenerationalNarrativesProjectionOut,
)
async def get_owner_generational_narratives(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
) -> GenerationalNarrativesProjectionOut:
    document = project_generational_narratives(
        owner_id, _owner_checkpoint(request, run_id, owner_id)
    )
    _LOGGER.info(
        "route_owner_generational_narratives",
        route_template=(
            "GET /v1/simulations/{run_id}/owners/{owner_id}/"
            "cultural-narratives/generational"
        ),
        status=200,
        run_id=run_id,
        heads=document.head_count,
    )
    return GenerationalNarrativesProjectionOut(
        owner_id=document.owner_id,
        availability=AvailabilityOut(document.availability),
        head_count=document.head_count,
        items=tuple(
            GenerationalNarrativeItemSummaryOut(
                variant_id=item.variant_id,
                status=item.status,
                origin=item.origin,
                themes=item.themes,
                source_loss_state=item.source_loss_state,
                source_loss_reason=item.source_loss_reason,
                witness_count=item.witness_count,
                dead_witness_count=item.dead_witness_count,
                record_count=item.record_count,
                transition_count=item.transition_count,
                carrier_count=item.carrier_count,
                hop_count=item.hop_count,
                first_tick=item.first_tick,
                last_tick=item.last_tick,
                root_id=item.root_id,
                source_event_id=item.source_event_id,
            )
            for item in document.items
        ),
    )


@router.get(
    "/{run_id}/owners/{owner_id}/memories/summary",
    response_model=SubjectiveGraphSummaryOut,
)
async def get_memory_graph_summary(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
    service: InspectionService = Depends(get_inspection_service),
    settings: Settings = Depends(get_settings),
    after: str | None = Query(default=None, max_length=256),
    limit: int | None = Query(default=None, ge=1, le=1000),
) -> SubjectiveGraphSummaryOut:
    page_limit = limit if limit is not None else settings.api_max_page_size
    result = await service.graph_summary_page(
        run_id, owner_id, kind="memories", after=after, limit=page_limit
    )
    _LOGGER.info(
        "route_memory_graph_summary",
        route_template=(
            "GET /v1/simulations/{run_id}/owners/{owner_id}/memories/summary"
        ),
        status=200,
        run_id=run_id,
        count=result.count,
    )
    return result


@router.get(
    "/{run_id}/owners/{owner_id}/beliefs/summary",
    response_model=SubjectiveGraphSummaryOut,
)
async def get_belief_graph_summary(
    run_id: str,
    owner_id: str,
    request: Request,
    _: None = Depends(_debug),
    service: InspectionService = Depends(get_inspection_service),
    settings: Settings = Depends(get_settings),
    after: str | None = Query(default=None, max_length=256),
    limit: int | None = Query(default=None, ge=1, le=1000),
) -> SubjectiveGraphSummaryOut:
    page_limit = limit if limit is not None else settings.api_max_page_size
    result = await service.graph_summary_page(
        run_id, owner_id, kind="beliefs", after=after, limit=page_limit
    )
    _LOGGER.info(
        "route_belief_graph_summary",
        route_template=(
            "GET /v1/simulations/{run_id}/owners/{owner_id}/beliefs/summary"
        ),
        status=200,
        run_id=run_id,
        count=result.count,
    )
    return result


@router.get("/{run_id}/metrics", response_model=MetricCatalogOut)
async def metric_catalog(
    run_id: str,
    request: Request,
    _: None = Depends(_inspect),
    service: MetricReadService = Depends(get_metric_read_service),
) -> MetricCatalogOut:
    result = await service.catalog(run_id)
    _LOGGER.info(
        "route_metric_catalog",
        route_template="GET /v1/simulations/{run_id}/metrics",
        status=200,
        run_id=run_id,
        count=result.count,
    )
    return result


@router.get(
    "/{run_id}/metrics/{metric_set_id}/{metric_family}",
    response_model=MetricDocumentOut,
)
async def metric_document(
    run_id: str,
    metric_set_id: str,
    metric_family: str,
    request: Request,
    _: None = Depends(_inspect),
    service: MetricReadService = Depends(get_metric_read_service),
) -> MetricDocumentOut:
    result = await service.document(run_id, metric_set_id, metric_family)
    _LOGGER.info(
        "route_metric_document",
        route_template=(
            "GET /v1/simulations/{run_id}/metrics/{metric_set_id}/{metric_family}"
        ),
        status=200,
        run_id=run_id,
    )
    return result


# Re-export helpers for composition wiring without importing analysis.
def encode_metric_payload_b64(payload: bytes) -> str:
    return base64.b64encode(payload).decode("ascii")


def metric_catalog_item(
    *,
    metric_set_id: str,
    metric_family: str,
    evidence_manifest_hash: str,
    schema_version: str,
    content_hash: str,
) -> MetricCatalogItemOut:
    return MetricCatalogItemOut(
        metric_set_id=metric_set_id,
        metric_family=metric_family,
        evidence_manifest_hash=evidence_manifest_hash,
        schema_version=schema_version,
        content_hash_prefix=content_hash[:12],
    )


def empty_event_page(*, run_id: str, limit: int) -> EventPageOut:
    return EventPageOut(
        run_id=run_id,
        limit=limit,
        count=0,
        next_cursor=None,
        availability=AvailabilityOut.UNAVAILABLE,
        events=(),
    )


def event_summaries_from_world_events(
    events: tuple[object, ...],
) -> tuple[EventSummaryOut, ...]:
    """Extract tick/sequence/kind only from WorldEvent-like objects."""
    summaries: list[EventSummaryOut] = []
    for event in events:
        tick = int(getattr(event, "tick", 0))
        sequence = int(getattr(event, "sequence", 0))
        kind_obj = getattr(event, "kind", None)
        kind = getattr(kind_obj, "value", None) or str(kind_obj or "unknown")
        summaries.append(EventSummaryOut(tick=tick, sequence=sequence, kind=str(kind)))
    return tuple(summaries)
