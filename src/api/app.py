"""FastAPI composition root. Importing this module does not connect to PostgreSQL."""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Protocol, cast

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from api.civilization_cursor import CivilizationCursorCodec
from api.durable_runner import make_durable_runner_factory
from api.errors import ApiError, api_error_handler
from api.middleware import RequestIdMiddleware
from api.observer_admission import ObserverAdmission
from api.observer_replay_context import PersistenceObserverReplayContextSource
from api.observer_service import ObserverReadService
from api.persistence_services import (
    PersistenceCausalDebuggerService,
    PersistenceInspectionService,
    PersistenceMetricReadService,
    PersistenceReplayApiService,
)
from api.presentation_static import mount_presentation
from api.research_cultural_cursor import CulturalCursorCodec
from api.research_static import mount_research_ui
from api.routes import (
    accounting_ledgers_router,
    borders_router,
    branches_router,
    civilization_analytics_router,
    civilization_router,
    competing_theories_router,
    credit_relationships_router,
    debugger_router,
    delegation_representation_router,
    diplomacy_router,
    dispute_router,
    economic_cascades_router,
    economic_inequality_router,
    emergent_prices_router,
    evidence_testimony_router,
    formal_rule_router,
    health_router,
    infrastructure_networks_router,
    inspection_router,
    inter_society_relations_router,
    lineage_router,
    macro_society_router,
    market_institutions_router,
    migration_displacement_router,
    observer_comparison_router,
    observer_culture_router,
    observer_diplomacy_conflict_router,
    observer_economy_router,
    observer_institutions_router,
    observer_research_modes_router,
    observer_router,
    observer_stream_router,
    observer_v4_router,
    organization_router,
    organized_conflict_router,
    replay_router,
    replication_router,
    research_audit_router,
    research_matrix_router,
    research_reports_router,
    research_router,
    science_diffusion_router,
    scientific_hypotheses_router,
    scientific_institutions_router,
    scientific_models_router,
    simulations_router,
    social_mobility_router,
    streams_router,
    supply_chains_router,
    trade_networks_router,
    version_router,
)
from api.simulation_manager import SimulationManager
from infrastructure.database import create_database_resources, dispose_engine
from infrastructure.logging import (
    configure_logging,
    get_logger,
    log_bootstrap,
    log_lifecycle,
    log_setup_failure,
)
from infrastructure.settings import Settings, load_runtime_settings
from persistence import (
    create_branch_lineage_repository,
    create_cognition_trace_repository,
    create_debugger_event_lookup,
    create_debugger_lineage_ports,
    create_inspection_evidence_loader,
    create_metric_document_repository,
    create_metric_set_repository,
    create_run_control_repository,
    create_run_repository,
    create_snapshot_repository,
    create_stream_repository,
    create_tick_journal_repository,
)
from persistence.subjective_sqlalchemy import RelationshipDimensionReader
from simulation.replay import ReplayService

_LOGGER = get_logger("api.app")


class DisposableEngine(Protocol):
    async def dispose(self) -> None: ...


class DatabaseResourcesLike(Protocol):
    @property
    def engine(self) -> DisposableEngine: ...

    @property
    def session_factory(self) -> object: ...


DatabaseFactory = Callable[[Settings], DatabaseResourcesLike]


def _attach_persistence_services(app: FastAPI, session_factory: object) -> None:
    """Wire default persistence-backed facades unless tests already overrode them."""
    runs = create_run_repository(session_factory)  # type: ignore[arg-type]
    settings: Settings | None = getattr(app.state, "settings", None)
    if settings is None:
        _LOGGER.debug(
            "civilization_service_attach_skipped",
            reason_code="settings_unavailable",
        )
    elif (
        settings.civilization_root is not None
        and getattr(app.state, "civilization_service", None) is None
    ):
        try:
            from api.civilization_service import ArtifactCivilizationApiService
            from persistence.civilization_filesystem import create_civilization_reader

            app.state.civilization_service = ArtifactCivilizationApiService(
                create_civilization_reader(settings.civilization_root),
                cast(CivilizationCursorCodec, app.state.civilization_cursor_codec),
                runs,
            )
            _LOGGER.info(
                "civilization_service_attached",
                service="ArtifactCivilizationApiService",
            )
        except Exception:
            app.state.civilization_service = None
            _LOGGER.warning(
                "civilization_service_attach_failed",
                reason_code="civilization_storage_unavailable",
            )
    journal = create_tick_journal_repository(session_factory)  # type: ignore[arg-type]
    snapshots = create_snapshot_repository(session_factory)  # type: ignore[arg-type]
    replay = ReplayService(runs, journal, snapshots)

    if getattr(app.state, "inspection_service", None) is None:
        evidence = create_inspection_evidence_loader(session_factory)  # type: ignore[arg-type]
        app.state.inspection_service = PersistenceInspectionService(
            evidence=evidence,
            runs=runs,
            replay=replay,
        )
        _LOGGER.info(
            "[FIX] inspection_service_attached",
            service="PersistenceInspectionService",
        )
    if getattr(app.state, "metric_read_service", None) is None:
        app.state.metric_read_service = PersistenceMetricReadService(
            documents=create_metric_document_repository(session_factory),  # type: ignore[arg-type]
            metric_sets=create_metric_set_repository(session_factory),  # type: ignore[arg-type]
            runs=runs,
        )
        _LOGGER.info(
            "[FIX] metric_read_service_attached",
            service="PersistenceMetricReadService",
        )
    app.state.replay_service = replay
    if getattr(app.state, "replay_api_service", None) is None:
        app.state.replay_api_service = PersistenceReplayApiService(replay=replay)
        _LOGGER.info(
            "[FIX] replay_api_service_attached",
            service="PersistenceReplayApiService",
        )
    if getattr(app.state, "observer_service", None) is None:
        app.state.observer_service = ObserverReadService(
            replay=replay,
            relationships=RelationshipDimensionReader(session_factory),  # type: ignore[arg-type]
            lineage=create_branch_lineage_repository(session_factory),  # type: ignore[arg-type]
            replay_context=PersistenceObserverReplayContextSource(
                run_control=create_run_control_repository(session_factory)  # type: ignore[arg-type]
            ),
        )
        _LOGGER.info(
            "observer_service_attached",
            service="ObserverReadService",
        )
    active_settings = settings
    if active_settings is None:
        active_settings = getattr(app.state, "settings", None)
    if (
        active_settings is not None
        and getattr(app.state, "observer_v4_service", None) is None
    ):
        _attach_observer_v4_service(app, active_settings)
    if (
        active_settings is not None
        and getattr(app.state, "observer_diplomacy_conflict_service", None) is None
    ):
        _attach_observer_diplomacy_conflict_service(app, active_settings)
    if (
        active_settings is not None
        and getattr(app.state, "observer_economy_service", None) is None
    ):
        _attach_observer_economy_service(app, active_settings)
    if (
        active_settings is not None
        and getattr(app.state, "observer_institutions_service", None) is None
    ):
        _attach_observer_institutions_service(app, active_settings)
    if (
        active_settings is not None
        and getattr(app.state, "observer_culture_knowledge_service", None) is None
    ):
        _attach_observer_culture_knowledge_service(app, active_settings)
    if (
        active_settings is not None
        and getattr(app.state, "observer_comparison_service", None) is None
    ):
        _attach_observer_comparison_service(app, active_settings)
    if (
        active_settings is not None
        and getattr(app.state, "observer_research_modes_service", None) is None
    ):
        _attach_observer_research_modes_service(app, active_settings)
    if getattr(app.state, "observer_admission", None) is None:
        active_settings = settings
        if active_settings is None:
            active_settings = getattr(app.state, "settings", None)
        if active_settings is not None:
            app.state.observer_admission = ObserverAdmission(
                max_sessions=active_settings.observer_max_stream_sessions,
                max_concurrent_reads=(active_settings.observer_max_concurrent_reads),
            )
    if getattr(app.state, "debugger_service", None) is None:

        def _checkpoint_lookup(run_id: str, owner_id: str) -> object | None:
            manager = getattr(app.state, "simulation_manager", None)
            if manager is None or not hasattr(manager, "owner_runtime_checkpoint"):
                return None
            return cast(object, manager.owner_runtime_checkpoint(run_id, owner_id))

        app.state.debugger_service = PersistenceCausalDebuggerService(
            traces=create_cognition_trace_repository(session_factory),  # type: ignore[arg-type]
            events=create_debugger_event_lookup(session_factory),  # type: ignore[arg-type]
            lineage_ports=create_debugger_lineage_ports(
                session_factory,  # type: ignore[arg-type]
                checkpoint_lookup=_checkpoint_lookup,
            ),
            runs=runs,
        )
        _LOGGER.info(
            "debugger_service_attached",
            service="PersistenceCausalDebuggerService",
        )


def _attach_observer_v4_service(app: FastAPI, settings: Settings) -> None:
    from api.observer_v4_service import ObserverV4ReadService
    from observer.v4_representations import ObserverV4Family

    observer = getattr(app.state, "observer_service", None)
    if observer is None or not hasattr(observer, "resolve_v4_history"):
        app.state.observer_v4_service = None
        _LOGGER.warning(
            "observer_v4_service_attach_failed",
            reason_code="observer_unavailable",
        )
        return
    readers = {
        ObserverV4Family.ORGANIZATIONS: getattr(app.state, "organization_reader", None),
        ObserverV4Family.REPRESENTATIVES: getattr(
            app.state, "representation_reader", None
        ),
        ObserverV4Family.AGREEMENTS: getattr(app.state, "diplomacy_reader", None),
        ObserverV4Family.DISPUTES: getattr(app.state, "dispute_reader", None),
        ObserverV4Family.TRADE: getattr(app.state, "trade_networks_reader", None),
        ObserverV4Family.SUPPLY_NETWORKS: getattr(
            app.state, "supply_chain_reader", None
        ),
        ObserverV4Family.SCIENTIFIC_MODELS: getattr(
            app.state, "scientific_models_reader", None
        ),
        ObserverV4Family.MACRO_SOCIETY_ANALYTICS: getattr(
            app.state, "macro_society_reader", None
        ),
    }
    app.state.observer_v4_service = ObserverV4ReadService(
        observer,
        readers=readers,
        anchor_roots={
            ObserverV4Family.TRADE: settings.trade_networks_root,
            ObserverV4Family.SUPPLY_NETWORKS: settings.supply_chains_root,
            ObserverV4Family.SCIENTIFIC_MODELS: settings.scientific_models_root,
        },
        max_page_size=settings.api_max_page_size,
    )
    _LOGGER.info(
        "observer_v4_service_attached",
        configured_readers=sum(1 for reader in readers.values() if reader is not None),
    )


def _attach_observer_diplomacy_conflict_service(
    app: FastAPI, settings: Settings
) -> None:
    from api.observer_diplomacy_conflict_cursor import (
        ObserverDiplomacyConflictCursorCodec,
    )
    from api.observer_diplomacy_conflict_service import (
        ObserverDiplomacyConflictReadService,
    )

    observer = getattr(app.state, "observer_service", None)
    if observer is None or not hasattr(observer, "resolve_v4_history"):
        app.state.observer_diplomacy_conflict_service = None
        _LOGGER.warning(
            "observer_diplomacy_conflict_service_attach_failed",
            reason_code="observer_unavailable",
        )
        return
    cursor_codec = None
    if settings.observer_diplomacy_conflict_cursor_key is not None:
        cursor_codec = ObserverDiplomacyConflictCursorCodec(
            settings.observer_diplomacy_conflict_cursor_key.get_secret_value().encode(
                "utf-8"
            )
        )
    evidence_reader = None
    if settings.observer_diplomacy_conflict_root is not None:
        from persistence.observer_diplomacy_conflict_filesystem import (
            create_observer_diplomacy_conflict_reader,
        )

        evidence_reader = create_observer_diplomacy_conflict_reader(
            settings.observer_diplomacy_conflict_root
        )
    app.state.observer_diplomacy_conflict_service = (
        ObserverDiplomacyConflictReadService(
            observer,
            borders_reader=getattr(app.state, "borders_reader", None),
            diplomacy_reader=getattr(app.state, "diplomacy_reader", None),
            organized_conflict_reader=getattr(
                app.state, "organized_conflict_reader", None
            ),
            migration_reader=getattr(app.state, "migration_displacement_reader", None),
            representation_reader=getattr(app.state, "representation_reader", None),
            evidence_reader=evidence_reader,
            cursor_codec=cursor_codec,
            max_page_size=settings.api_max_page_size,
        )
    )
    _LOGGER.info(
        "observer_diplomacy_conflict_service_attached",
        has_evidence_reader=evidence_reader is not None,
        has_cursor_key=cursor_codec is not None,
    )


def _attach_observer_institutions_service(app: FastAPI, settings: Settings) -> None:
    from api.observer_institutions_cursor import ObserverInstitutionsCursorCodec
    from api.observer_institutions_service import ObserverInstitutionsReadService
    from persistence.observer_institutions_filesystem import (
        create_institution_reader,
    )

    observer = getattr(app.state, "observer_service", None)
    if observer is None or not hasattr(observer, "resolve_v4_history"):
        app.state.observer_institutions_service = None
        _LOGGER.warning(
            "observer_institutions_service_attach_failed",
            reason_code="observer_unavailable",
        )
        return
    if (
        settings.observer_institutions_root is None
        or settings.observer_institutions_cursor_key is None
    ):
        app.state.observer_institutions_service = None
        return
    reader = create_institution_reader(settings.observer_institutions_root)
    cursor = ObserverInstitutionsCursorCodec(
        settings.observer_institutions_cursor_key.get_secret_value().encode("utf-8")
    )
    app.state.observer_institutions_service = ObserverInstitutionsReadService(
        reader, observer, cursor
    )
    _LOGGER.info("observer_institutions_service_attached")


def _attach_observer_culture_knowledge_service(
    app: FastAPI, settings: Settings
) -> None:
    from api.observer_culture_cursor import ObserverCultureCursorCodec
    from api.observer_culture_service import ObserverCultureReadService
    from persistence.observer_culture_knowledge_filesystem import (
        create_culture_knowledge_reader,
    )

    observer = getattr(app.state, "observer_service", None)
    if observer is None or not hasattr(observer, "resolve_v4_history"):
        app.state.observer_culture_knowledge_service = None
        _LOGGER.warning(
            "observer_culture_knowledge_service_attach_failed",
            reason_code="observer_unavailable",
        )
        return
    if (
        settings.observer_culture_knowledge_root is None
        or settings.observer_culture_knowledge_cursor_key is None
    ):
        app.state.observer_culture_knowledge_service = None
        return
    reader = create_culture_knowledge_reader(settings.observer_culture_knowledge_root)
    cursor = ObserverCultureCursorCodec(
        settings.observer_culture_knowledge_cursor_key.get_secret_value().encode(
            "utf-8"
        )
    )
    app.state.observer_culture_knowledge_service = ObserverCultureReadService(
        reader, observer, cursor
    )
    _LOGGER.info("observer_culture_knowledge_service_attached")


def _attach_observer_comparison_service(
    app: FastAPI, settings: Settings
) -> None:
    from api.observer_comparison_cursor import ObserverComparisonCursorCodec
    from api.observer_comparison_service import ObserverComparisonReadService
    from persistence.observer_comparison_filesystem import (
        create_comparison_reader,
    )

    if (
        settings.observer_comparison_root is None
        or settings.observer_comparison_cursor_key is None
    ):
        app.state.observer_comparison_service = None
        return
    reader = create_comparison_reader(settings.observer_comparison_root)
    if reader is None:
        app.state.observer_comparison_service = None
        return
    cursor = ObserverComparisonCursorCodec(
        settings.observer_comparison_cursor_key.get_secret_value().encode("utf-8")
    )
    app.state.observer_comparison_service = ObserverComparisonReadService(
        reader, cursor
    )
    _LOGGER.info("observer_comparison_service_attached")


def _attach_observer_economy_service(app: FastAPI, settings: Settings) -> None:
    from api.observer_economy_cursor import ObserverEconomyCursorCodec
    from api.observer_economy_service import ObserverEconomyReadService
    from persistence import create_run_control_repository
    from persistence.observer_economy_filesystem import (
        create_observer_economy_reader,
    )

    replay = getattr(app.state, "replay_service", None)
    database = getattr(app.state, "database", None)
    if (
        settings.observer_economy_root is None
        or settings.observer_economy_cursor_key is None
        or replay is None
        or database is None
    ):
        app.state.observer_economy_service = None
        _LOGGER.info(
            "observer_economy_service_disabled",
            has_root=settings.observer_economy_root is not None,
            has_cursor_key=settings.observer_economy_cursor_key is not None,
        )
        return
    app.state.observer_economy_service = ObserverEconomyReadService(
        reader=create_observer_economy_reader(settings.observer_economy_root),
        replay=replay,
        run_control=create_run_control_repository(database.session_factory),
        cursor=ObserverEconomyCursorCodec(
            settings.observer_economy_cursor_key.get_secret_value().encode("utf-8")
        ),
        max_page_size=settings.api_max_page_size,
    )
    _LOGGER.info("observer_economy_service_attached")


def _attach_observer_research_modes_service(app: FastAPI, settings: Settings) -> None:
    from api.observer_research_modes import ObserverResearchModesReadService
    from api.observer_research_science import ObserverResearchScience
    from simulation.observer_research_modes import ObserverResearchFamily

    observer = getattr(app.state, "observer_service", None)
    if observer is None or not hasattr(observer, "resolve_v4_history"):
        app.state.observer_research_modes_service = None
        _LOGGER.warning(
            "observer_research_modes_service_attach_failed",
            reason_code="observer_unavailable",
        )
        return
    science_readers = {
        ObserverResearchFamily.SCIENCE_HYPOTHESES: getattr(
            app.state, "scientific_hypotheses_reader", None
        ),
        ObserverResearchFamily.SCIENCE_MODELS: getattr(
            app.state, "scientific_models_reader", None
        ),
        ObserverResearchFamily.SCIENCE_DIFFUSION: getattr(
            app.state, "science_diffusion_reader", None
        ),
        ObserverResearchFamily.SCIENCE_THEORIES: getattr(
            app.state, "competing_theories_reader", None
        ),
    }
    science = ObserverResearchScience(
        hypotheses_reader=science_readers[ObserverResearchFamily.SCIENCE_HYPOTHESES],
        models_reader=science_readers[ObserverResearchFamily.SCIENCE_MODELS],
        diffusion_reader=science_readers[ObserverResearchFamily.SCIENCE_DIFFUSION],
        theories_reader=science_readers[ObserverResearchFamily.SCIENCE_THEORIES],
        anchor_roots={
            ObserverResearchFamily.SCIENCE_HYPOTHESES: (
                settings.scientific_hypotheses_root
            ),
            ObserverResearchFamily.SCIENCE_MODELS: settings.scientific_models_root,
            ObserverResearchFamily.SCIENCE_DIFFUSION: (settings.science_diffusion_root),
            ObserverResearchFamily.SCIENCE_THEORIES: (settings.competing_theories_root),
        },
    )
    app.state.observer_research_modes_service = ObserverResearchModesReadService(
        observer,
        science=science,
        max_page_size=settings.api_max_page_size,
    )
    _LOGGER.info(
        "observer_research_modes_service_attached",
        configured_science_readers=sum(
            1 for reader in science_readers.values() if reader is not None
        ),
    )


async def _api_error_exception_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    """Starlette-compatible wrapper (handler signature uses Exception)."""
    if not isinstance(exc, ApiError):
        raise exc
    response = await api_error_handler(request, exc)
    if (
        "/civilization-analytics" in request.url.path
        or "/observer/representations/" in request.url.path
        or "/observer/diplomacy-conflict" in request.url.path
        or "/observer/research-modes" in request.url.path
        or "/observer/institutions" in request.url.path
        or "/observer/culture-knowledge" in request.url.path
        or "/observer/comparison" in request.url.path
    ):
        response.headers["Cache-Control"] = "no-store"
    return response


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    factory: DatabaseFactory = app.state.database_factory
    manager: SimulationManager | None = getattr(app.state, "simulation_manager", None)
    try:
        resources = factory(settings)
    except Exception:
        log_setup_failure("database_factory_failed")
        raise
    app.state.database = resources
    if hasattr(resources, "session_factory"):
        if manager is None and getattr(app.state, "attach_default_manager", True):
            run_control = create_run_control_repository(
                resources.session_factory  # type: ignore[arg-type]
            )
            app.state.run_control_repository = run_control
            app.state.stream_repository = create_stream_repository(
                resources.session_factory  # type: ignore[arg-type]
            )
            app.state.simulation_manager = SimulationManager(
                settings=settings,
                run_control=run_control,
                journal=create_tick_journal_repository(
                    resources.session_factory  # type: ignore[arg-type]
                ),
                runner_factory=make_durable_runner_factory(
                    resources.session_factory,  # type: ignore[arg-type]
                    settings=settings,
                ),
            )
        _attach_persistence_services(app, resources.session_factory)
    log_lifecycle("app_started")
    try:
        yield
        log_lifecycle("app_stopping")
    finally:
        active = getattr(app.state, "simulation_manager", None)
        if isinstance(active, SimulationManager):
            await active.drain()
        fanout = getattr(app.state, "stream_fanout", None)
        if fanout is not None and hasattr(fanout, "close"):
            fanout.close()
        await dispose_engine(resources.engine)
        log_lifecycle("app_stopped")


def _attach_macro_society_reader(app: FastAPI) -> None:
    from api.macro_society_cursor import MacroSocietyCursorCodec
    from persistence.macro_society_filesystem import create_macro_society_reader

    settings: Settings = app.state.settings
    secret = (
        settings.macro_society_cursor_key.get_secret_value().encode("utf-8")
        if settings.macro_society_cursor_key is not None
        else None
    )
    app.state.macro_society_cursor_codec = MacroSocietyCursorCodec.from_secret(secret)
    app.state.macro_society_reader = create_macro_society_reader(
        settings.macro_society_root
    )


def _attach_civilization_analytics_reader(app: FastAPI) -> None:
    from api.civilization_analytics_cursor import (
        CivilizationAnalyticsCursorCodec,
    )
    from persistence.civilization_analytics_filesystem import (
        create_civilization_analytics_reader,
    )

    settings: Settings = app.state.settings
    secret = (
        settings.civilization_analytics_cursor_key.get_secret_value().encode("utf-8")
        if settings.civilization_analytics_cursor_key is not None
        else None
    )
    if settings.civilization_analytics_root is None or secret is None:
        app.state.civilization_analytics_cursor_codec = None
        app.state.civilization_analytics_reader = None
        return
    app.state.civilization_analytics_cursor_codec = (
        CivilizationAnalyticsCursorCodec.from_secret(secret)
    )
    app.state.civilization_analytics_reader = create_civilization_analytics_reader(
        settings.civilization_analytics_root
    )


def _attach_organization_reader(app: FastAPI) -> None:
    from api.organization_cursor import OrganizationCursorCodec
    from persistence.organization_filesystem import create_organization_reader
    from persistence.organization_lineage_filesystem import (
        create_organization_lineage_reader,
    )

    settings: Settings = app.state.settings
    secret = (
        settings.organization_cursor_key.get_secret_value().encode("utf-8")
        if settings.organization_cursor_key is not None
        else None
    )
    if settings.organization_root is None or secret is None:
        app.state.organization_cursor_codec = None
        app.state.organization_reader = None
        app.state.organization_lineage_reader = None
        return
    app.state.organization_cursor_codec = OrganizationCursorCodec.from_secret(secret)
    app.state.organization_reader = create_organization_reader(
        settings.organization_root
    )
    app.state.organization_lineage_reader = create_organization_lineage_reader(
        settings.organization_root
    )


def _attach_formal_rule_reader(app: FastAPI) -> None:
    from api.formal_rule_cursor import FormalRuleCursorCodec
    from persistence.formal_rule_filesystem import create_formal_rule_reader

    settings: Settings = app.state.settings
    secret = (
        settings.formal_rule_cursor_key.get_secret_value().encode("utf-8")
        if settings.formal_rule_cursor_key is not None
        else None
    )
    if settings.formal_rule_root is None or secret is None:
        app.state.formal_rule_cursor_codec = None
        app.state.formal_rule_reader = None
        return
    app.state.formal_rule_cursor_codec = FormalRuleCursorCodec.from_secret(secret)
    app.state.formal_rule_reader = create_formal_rule_reader(settings.formal_rule_root)


def _attach_dispute_reader(app: FastAPI) -> None:
    from api.dispute_cursor import DisputeCursorCodec
    from persistence.dispute_filesystem import create_dispute_reader

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.dispute_cursor_codec = None
        app.state.dispute_reader = None
        _LOGGER.debug("dispute_reader_skipped", reason_code="settings_unavailable")
        return
    secret = (
        settings.dispute_cursor_key.get_secret_value().encode("utf-8")
        if settings.dispute_cursor_key is not None
        else None
    )
    if settings.dispute_root is None or secret is None:
        app.state.dispute_cursor_codec = None
        app.state.dispute_reader = None
        return
    app.state.dispute_cursor_codec = DisputeCursorCodec.from_secret(secret)
    app.state.dispute_reader = create_dispute_reader(settings.dispute_root)


def _attach_evidence_testimony_reader(app: FastAPI) -> None:
    from api.evidence_testimony_cursor import EvidenceTestimonyCursorCodec
    from persistence.evidence_testimony_filesystem import (
        create_evidence_testimony_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.evidence_testimony_cursor_codec = None
        app.state.evidence_testimony_reader = None
        return
    secret = (
        settings.evidence_cursor_key.get_secret_value().encode("utf-8")
        if settings.evidence_cursor_key is not None
        else None
    )
    if settings.evidence_root is None or secret is None:
        app.state.evidence_testimony_cursor_codec = None
        app.state.evidence_testimony_reader = None
        return
    app.state.evidence_testimony_cursor_codec = (
        EvidenceTestimonyCursorCodec.from_secret(secret)
    )
    app.state.evidence_testimony_reader = create_evidence_testimony_reader(
        settings.evidence_root
    )


def _attach_organized_conflict_reader(app: FastAPI) -> None:
    from api.organized_conflict_cursor import OrganizedConflictCursorCodec
    from persistence.organized_conflict_filesystem import (
        create_organized_conflict_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.organized_conflict_cursor_codec = None
        app.state.organized_conflict_reader = None
        return
    secret = (
        settings.organized_conflict_cursor_key.get_secret_value().encode("utf-8")
        if settings.organized_conflict_cursor_key is not None
        else None
    )
    if settings.organized_conflict_root is None or secret is None:
        app.state.organized_conflict_cursor_codec = None
        app.state.organized_conflict_reader = None
        return
    app.state.organized_conflict_cursor_codec = (
        OrganizedConflictCursorCodec.from_secret(secret)
    )
    app.state.organized_conflict_reader = create_organized_conflict_reader(
        settings.organized_conflict_root
    )


def _attach_borders_reader(app: FastAPI) -> None:
    from api.borders_cursor import BordersCursorCodec
    from persistence.borders_filesystem import create_borders_reader

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.borders_cursor_codec = None
        app.state.borders_reader = None
        return
    secret = (
        settings.borders_cursor_key.get_secret_value().encode("utf-8")
        if settings.borders_cursor_key is not None
        else None
    )
    if settings.borders_root is None or secret is None:
        app.state.borders_cursor_codec = None
        app.state.borders_reader = None
        return
    app.state.borders_cursor_codec = BordersCursorCodec.from_secret(secret)
    app.state.borders_reader = create_borders_reader(settings.borders_root)


def _attach_migration_displacement_reader(app: FastAPI) -> None:
    from api.migration_displacement_cursor import MigrationDisplacementCursorCodec
    from persistence.migration_displacement_filesystem import (
        create_migration_displacement_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.migration_displacement_cursor_codec = None
        app.state.migration_displacement_reader = None
        return
    secret = (
        settings.migration_displacement_cursor_key.get_secret_value().encode("utf-8")
        if settings.migration_displacement_cursor_key is not None
        else None
    )
    if settings.migration_displacement_root is None or secret is None:
        app.state.migration_displacement_cursor_codec = None
        app.state.migration_displacement_reader = None
        return
    app.state.migration_displacement_cursor_codec = (
        MigrationDisplacementCursorCodec.from_secret(secret)
    )
    app.state.migration_displacement_reader = create_migration_displacement_reader(
        settings.migration_displacement_root
    )


def _attach_inter_society_relations_reader(app: FastAPI) -> None:
    from api.inter_society_relations_cursor import InterSocietyRelationsCursorCodec
    from persistence.inter_society_relations_filesystem import (
        create_inter_society_relations_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.inter_society_relations_cursor_codec = None
        app.state.inter_society_relations_reader = None
        return
    secret = (
        settings.inter_society_relations_cursor_key.get_secret_value().encode("utf-8")
        if settings.inter_society_relations_cursor_key is not None
        else None
    )
    if settings.inter_society_relations_root is None or secret is None:
        app.state.inter_society_relations_cursor_codec = None
        app.state.inter_society_relations_reader = None
        _LOGGER.debug(
            "inter_society_relations_attach enabled=false root=%s cursor=%s",
            False,
            False,
        )
        return
    app.state.inter_society_relations_cursor_codec = (
        InterSocietyRelationsCursorCodec.from_secret(secret)
    )
    app.state.inter_society_relations_reader = create_inter_society_relations_reader(
        settings.inter_society_relations_root
    )
    _LOGGER.debug(
        "inter_society_relations_attach enabled=true root=%s cursor=%s",
        True,
        True,
    )


def _attach_trade_networks_reader(app: FastAPI) -> None:
    from api.trade_networks_cursor import TradeNetworksCursorCodec
    from persistence.trade_networks_filesystem import (
        create_trade_networks_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.trade_networks_cursor_codec = None
        app.state.trade_networks_reader = None
        return
    secret = (
        settings.trade_networks_cursor_key.get_secret_value().encode("utf-8")
        if settings.trade_networks_cursor_key is not None
        else None
    )
    if settings.trade_networks_root is None or secret is None:
        app.state.trade_networks_cursor_codec = None
        app.state.trade_networks_reader = None
        _LOGGER.info("trade_networks_attach enabled=false")
        return
    app.state.trade_networks_cursor_codec = TradeNetworksCursorCodec.from_secret(secret)
    app.state.trade_networks_reader = create_trade_networks_reader(
        settings.trade_networks_root
    )
    _LOGGER.info("trade_networks_attach enabled=true")


def _attach_supply_chain_reader(app: FastAPI) -> None:
    from api.supply_chain_cursor import SupplyChainCursorCodec
    from persistence.supply_chain_filesystem import create_supply_chain_reader

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.supply_chain_cursor_codec = None
        app.state.supply_chain_reader = None
        return
    secret = (
        settings.supply_chains_cursor_key.get_secret_value().encode("utf-8")
        if settings.supply_chains_cursor_key is not None
        else None
    )
    if settings.supply_chains_root is None or secret is None:
        app.state.supply_chain_cursor_codec = None
        app.state.supply_chain_reader = None
        _LOGGER.info("supply_chain_attach enabled=false")
        return
    app.state.supply_chain_cursor_codec = SupplyChainCursorCodec.from_secret(secret)
    app.state.supply_chain_reader = create_supply_chain_reader(
        settings.supply_chains_root
    )
    _LOGGER.info("supply_chain_attach enabled=true")


def _attach_market_institutions_reader(app: FastAPI) -> None:
    from api.market_institutions_cursor import MarketInstitutionsCursorCodec
    from persistence.market_institutions_filesystem import (
        create_market_institutions_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.market_institutions_cursor_codec = None
        app.state.market_institutions_reader = None
        return
    secret = (
        settings.market_institutions_cursor_key.get_secret_value().encode("utf-8")
        if settings.market_institutions_cursor_key is not None
        else None
    )
    if settings.market_institutions_root is None or secret is None:
        app.state.market_institutions_cursor_codec = None
        app.state.market_institutions_reader = None
        _LOGGER.info("market_institutions_attach enabled=false")
        return
    app.state.market_institutions_cursor_codec = (
        MarketInstitutionsCursorCodec.from_secret(secret)
    )
    app.state.market_institutions_reader = create_market_institutions_reader(
        settings.market_institutions_root
    )
    _LOGGER.info("market_institutions_attach enabled=true")


def _attach_emergent_prices_reader(app: FastAPI) -> None:
    from api.emergent_prices_cursor import EmergentPricesCursorCodec
    from persistence.emergent_prices_filesystem import (
        create_emergent_prices_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.emergent_prices_cursor_codec = None
        app.state.emergent_prices_reader = None
        return
    secret = (
        settings.emergent_prices_cursor_key.get_secret_value().encode("utf-8")
        if settings.emergent_prices_cursor_key is not None
        else None
    )
    if settings.emergent_prices_root is None or secret is None:
        app.state.emergent_prices_cursor_codec = None
        app.state.emergent_prices_reader = None
        _LOGGER.info("emergent_prices_attach enabled=false")
        return
    app.state.emergent_prices_cursor_codec = EmergentPricesCursorCodec.from_secret(
        secret
    )
    app.state.emergent_prices_reader = create_emergent_prices_reader(
        settings.emergent_prices_root
    )
    _LOGGER.info("emergent_prices_attach enabled=true")


def _attach_accounting_ledgers_reader(app: FastAPI) -> None:
    from api.accounting_ledgers_cursor import AccountingLedgersCursorCodec
    from persistence.accounting_ledgers_filesystem import (
        create_accounting_ledgers_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.accounting_ledgers_cursor_codec = None
        app.state.accounting_ledgers_reader = None
        return
    secret = (
        settings.accounting_ledgers_cursor_key.get_secret_value().encode("utf-8")
        if settings.accounting_ledgers_cursor_key is not None
        else None
    )
    if settings.accounting_ledgers_root is None or secret is None:
        app.state.accounting_ledgers_cursor_codec = None
        app.state.accounting_ledgers_reader = None
        _LOGGER.info("accounting_ledgers_attach enabled=false")
        return
    app.state.accounting_ledgers_cursor_codec = (
        AccountingLedgersCursorCodec.from_secret(secret)
    )
    app.state.accounting_ledgers_reader = create_accounting_ledgers_reader(
        settings.accounting_ledgers_root
    )
    _LOGGER.info("accounting_ledgers_router_ready")


def _attach_economic_inequality_reader(app: FastAPI) -> None:
    from api.economic_inequality_cursor import EconomicInequalityCursorCodec
    from persistence.economic_inequality_filesystem import (
        create_economic_inequality_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.economic_inequality_cursor_codec = None
        app.state.economic_inequality_reader = None
        return
    secret = (
        settings.economic_inequality_cursor_key.get_secret_value().encode("utf-8")
        if settings.economic_inequality_cursor_key is not None
        else None
    )
    if settings.economic_inequality_root is None or secret is None:
        app.state.economic_inequality_cursor_codec = None
        app.state.economic_inequality_reader = None
        _LOGGER.info("economic_inequality_attach enabled=false")
        return
    app.state.economic_inequality_cursor_codec = (
        EconomicInequalityCursorCodec.from_secret(secret)
    )
    app.state.economic_inequality_reader = create_economic_inequality_reader(
        settings.economic_inequality_root
    )
    _LOGGER.info("economic_inequality_router_ready")


def _attach_economic_cascades_reader(app: FastAPI) -> None:
    from api.economic_cascades_cursor import EconomicCascadesCursorCodec
    from persistence.economic_cascades_filesystem import (
        economic_cascades_store_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.economic_cascades_cursor_codec = None
        app.state.economic_cascades_reader = None
        return
    secret = (
        settings.economic_cascades_cursor_key.get_secret_value().encode("utf-8")
        if settings.economic_cascades_cursor_key is not None
        else None
    )
    if settings.economic_cascades_root is None or secret is None:
        app.state.economic_cascades_cursor_codec = None
        app.state.economic_cascades_reader = None
        _LOGGER.info("economic_cascades_attach enabled=false")
        return
    app.state.economic_cascades_cursor_codec = EconomicCascadesCursorCodec.from_secret(
        secret
    )
    app.state.economic_cascades_reader = economic_cascades_store_reader(
        settings.economic_cascades_root
    )
    _LOGGER.info("economic_cascades_reader_attached enabled=true")


def _attach_scientific_replication_reader(app: FastAPI) -> None:
    from api.replication_cursor import ReplicationCursorCodec
    from persistence.replication_filesystem import replication_store_reader
    from simulation.replication_ports import ReplicationPublicationOptions

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.scientific_replication_cursor_codec = None
        app.state.scientific_replication_reader = None
        return
    secret = (
        settings.scientific_replication_cursor_key.get_secret_value().encode("utf-8")
        if settings.scientific_replication_cursor_key is not None
        else None
    )
    if settings.scientific_replication_root is None or secret is None:
        app.state.scientific_replication_cursor_codec = None
        app.state.scientific_replication_reader = None
        _LOGGER.info("scientific_replication_attach enabled=false")
        return
    app.state.scientific_replication_cursor_codec = ReplicationCursorCodec.from_secret(
        secret
    )
    app.state.scientific_replication_reader = replication_store_reader(
        settings.scientific_replication_root,
        options=ReplicationPublicationOptions(enabled=True),
    )
    _LOGGER.info("scientific_replication_reader_attached enabled=true")


def _attach_scientific_models_reader(app: FastAPI) -> None:
    from api.scientific_models_cursor import ScientificModelsCursorCodec
    from persistence.scientific_models_filesystem import (
        ScientificModelsStoreOptions,
        scientific_models_store_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.scientific_models_cursor_codec = None
        app.state.scientific_models_reader = None
        return
    secret = (
        settings.scientific_models_cursor_key.get_secret_value().encode("utf-8")
        if settings.scientific_models_cursor_key is not None
        else None
    )
    if settings.scientific_models_root is None or secret is None:
        app.state.scientific_models_cursor_codec = None
        app.state.scientific_models_reader = None
        _LOGGER.info("scientific_models_attach enabled=false")
        return
    app.state.scientific_models_cursor_codec = ScientificModelsCursorCodec.from_secret(
        secret
    )
    app.state.scientific_models_reader = scientific_models_store_reader(
        settings.scientific_models_root,
        options=ScientificModelsStoreOptions(enabled=True),
    )
    _LOGGER.info("scientific_models_reader_attached enabled=true")


def _attach_competing_theories_reader(app: FastAPI) -> None:
    from api.competing_theories_cursor import CompetingTheoriesCursorCodec
    from persistence.competing_theories_filesystem import (
        FilesystemCompetingTheoriesStore,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.competing_theories_cursor_codec = None
        app.state.competing_theories_reader = None
        return
    secret = (
        settings.competing_theories_cursor_key.get_secret_value().encode("utf-8")
        if settings.competing_theories_cursor_key is not None
        else None
    )
    if settings.competing_theories_root is None or secret is None:
        app.state.competing_theories_cursor_codec = None
        app.state.competing_theories_reader = None
        _LOGGER.info("competing_theories_attach enabled=false")
        return
    app.state.competing_theories_cursor_codec = (
        CompetingTheoriesCursorCodec.from_secret(secret)
    )
    app.state.competing_theories_reader = FilesystemCompetingTheoriesStore(
        settings.competing_theories_root
    )
    _LOGGER.info("competing_theories_reader_attached enabled=true")


def _attach_scientific_institutions_reader(app: FastAPI) -> None:
    from api.scientific_institutions_cursor import (
        ScientificInstitutionsCursorCodec,
    )
    from persistence.scientific_institutions_filesystem import (
        FilesystemScientificInstitutionsStore,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.scientific_institutions_cursor_codec = None
        app.state.scientific_institutions_reader = None
        return
    secret = (
        settings.scientific_institutions_cursor_key.get_secret_value().encode("utf-8")
        if settings.scientific_institutions_cursor_key is not None
        else None
    )
    if settings.scientific_institutions_root is None or secret is None:
        app.state.scientific_institutions_cursor_codec = None
        app.state.scientific_institutions_reader = None
        _LOGGER.info("scientific_institutions_attach enabled=false")
        return
    app.state.scientific_institutions_cursor_codec = (
        ScientificInstitutionsCursorCodec.from_secret(secret)
    )
    app.state.scientific_institutions_reader = FilesystemScientificInstitutionsStore(
        settings.scientific_institutions_root
    )
    _LOGGER.info("scientific_institutions_reader_attached enabled=true")


def _attach_science_diffusion_reader(app: FastAPI) -> None:
    from api.science_diffusion_cursor import ScienceDiffusionCursorCodec
    from persistence.science_diffusion_filesystem import (
        FilesystemScienceDiffusionStore,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.science_diffusion_cursor_codec = None
        app.state.science_diffusion_reader = None
        return
    secret = (
        settings.science_diffusion_cursor_key.get_secret_value().encode("utf-8")
        if settings.science_diffusion_cursor_key is not None
        else None
    )
    if settings.science_diffusion_root is None or secret is None:
        app.state.science_diffusion_cursor_codec = None
        app.state.science_diffusion_reader = None
        _LOGGER.info("science_diffusion_attach enabled=false")
        return
    app.state.science_diffusion_cursor_codec = ScienceDiffusionCursorCodec.from_secret(
        secret
    )
    app.state.science_diffusion_reader = FilesystemScienceDiffusionStore(
        settings.science_diffusion_root
    )
    _LOGGER.info("science_diffusion_reader_attached enabled=true")


def _attach_scientific_hypotheses_reader(app: FastAPI) -> None:
    from api.scientific_hypotheses_cursor import (
        ScientificHypothesesCursorCodec,
    )
    from persistence.scientific_hypotheses_filesystem import (
        scientific_hypotheses_store_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.scientific_hypotheses_cursor_codec = None
        app.state.scientific_hypotheses_reader = None
        return
    secret = (
        settings.scientific_hypotheses_cursor_key.get_secret_value().encode("utf-8")
        if settings.scientific_hypotheses_cursor_key is not None
        else None
    )
    if settings.scientific_hypotheses_root is None or secret is None:
        app.state.scientific_hypotheses_cursor_codec = None
        app.state.scientific_hypotheses_reader = None
        _LOGGER.info("scientific_hypotheses_attach enabled=false")
        return
    app.state.scientific_hypotheses_cursor_codec = (
        ScientificHypothesesCursorCodec.from_secret(secret)
    )
    app.state.scientific_hypotheses_reader = scientific_hypotheses_store_reader(
        settings.scientific_hypotheses_root
    )
    _LOGGER.info("scientific_hypotheses_reader_attached enabled=true")


def _attach_social_mobility_reader(app: FastAPI) -> None:
    from api.social_mobility_cursor import SocialMobilityCursorCodec
    from persistence.social_mobility_filesystem import (
        create_social_mobility_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.social_mobility_cursor_codec = None
        app.state.social_mobility_reader = None
        return
    secret = (
        settings.social_mobility_cursor_key.get_secret_value().encode("utf-8")
        if settings.social_mobility_cursor_key is not None
        else None
    )
    if settings.social_mobility_root is None or secret is None:
        app.state.social_mobility_cursor_codec = None
        app.state.social_mobility_reader = None
        _LOGGER.info("social_mobility_attach enabled=false")
        return
    app.state.social_mobility_cursor_codec = SocialMobilityCursorCodec.from_secret(
        secret
    )
    app.state.social_mobility_reader = create_social_mobility_reader(
        settings.social_mobility_root
    )
    _LOGGER.info("social_mobility_router_ready")


def _attach_credit_relationships_reader(app: FastAPI) -> None:
    from api.credit_relationships_cursor import CreditRelationshipsCursorCodec
    from persistence.credit_relationships_filesystem import (
        create_credit_relationships_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.credit_relationships_cursor_codec = None
        app.state.credit_relationships_reader = None
        return
    secret = (
        settings.credit_relationships_cursor_key.get_secret_value().encode("utf-8")
        if settings.credit_relationships_cursor_key is not None
        else None
    )
    if settings.credit_relationships_root is None or secret is None:
        app.state.credit_relationships_cursor_codec = None
        app.state.credit_relationships_reader = None
        _LOGGER.info("credit_relationships_attach enabled=false")
        return
    app.state.credit_relationships_cursor_codec = (
        CreditRelationshipsCursorCodec.from_secret(secret)
    )
    app.state.credit_relationships_reader = create_credit_relationships_reader(
        settings.credit_relationships_root
    )
    _LOGGER.info("credit_relationships_attach enabled=true")


def _attach_infrastructure_networks_reader(app: FastAPI) -> None:
    from api.infrastructure_networks_cursor import InfrastructureNetworksCursorCodec
    from persistence.infrastructure_filesystem import (
        create_infrastructure_networks_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.infrastructure_networks_cursor_codec = None
        app.state.infrastructure_networks_reader = None
        return
    secret = (
        settings.infrastructure_networks_cursor_key.get_secret_value().encode("utf-8")
        if settings.infrastructure_networks_cursor_key is not None
        else None
    )
    if settings.infrastructure_networks_root is None or secret is None:
        app.state.infrastructure_networks_cursor_codec = None
        app.state.infrastructure_networks_reader = None
        _LOGGER.info(
            "infrastructure_networks_attach enabled=false root=%s cursor=%s",
            settings.infrastructure_networks_root is not None,
            secret is not None,
        )
        return
    app.state.infrastructure_networks_cursor_codec = (
        InfrastructureNetworksCursorCodec.from_secret(secret)
    )
    app.state.infrastructure_networks_reader = create_infrastructure_networks_reader(
        settings.infrastructure_networks_root
    )
    _LOGGER.info(
        "infrastructure_networks_attach enabled=true root=%s cursor=%s",
        True,
        True,
    )


def _attach_diplomacy_reader(app: FastAPI) -> None:
    from api.diplomacy_cursor import DiplomacyCursorCodec
    from persistence.diplomacy_filesystem import create_diplomacy_reader

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.diplomacy_cursor_codec = None
        app.state.diplomacy_reader = None
        return
    secret = (
        settings.diplomacy_cursor_key.get_secret_value().encode("utf-8")
        if settings.diplomacy_cursor_key is not None
        else None
    )
    if settings.diplomacy_root is None or secret is None:
        app.state.diplomacy_cursor_codec = None
        app.state.diplomacy_reader = None
        return
    app.state.diplomacy_cursor_codec = DiplomacyCursorCodec.from_secret(secret)
    app.state.diplomacy_reader = create_diplomacy_reader(settings.diplomacy_root)


def _attach_delegation_representation_reader(app: FastAPI) -> None:
    from api.delegation_representation_cursor import (
        DelegationRepresentationCursorCodec,
    )
    from persistence.delegation_representation_filesystem import (
        create_delegation_representation_reader,
    )

    settings = getattr(app.state, "settings", None)
    if not isinstance(settings, Settings):
        app.state.representation_cursor_codec = None
        app.state.representation_reader = None
        return
    secret = (
        settings.representation_cursor_key.get_secret_value().encode("utf-8")
        if settings.representation_cursor_key is not None
        else None
    )
    if settings.representation_root is None or secret is None:
        app.state.representation_cursor_codec = None
        app.state.representation_reader = None
        return
    app.state.representation_cursor_codec = (
        DelegationRepresentationCursorCodec.from_secret(secret)
    )
    app.state.representation_reader = create_delegation_representation_reader(
        settings.representation_root
    )


def _attach_lineage_service(app: FastAPI) -> None:
    from api.lineage_cursor import LineageCursorCodec

    settings: Settings = app.state.settings
    secret = (
        settings.lineage_cursor_key.get_secret_value().encode("utf-8")
        if settings.lineage_cursor_key is not None
        else None
    )
    try:
        codec = getattr(app.state, "lineage_cursor_codec", None)
        if codec is None:
            codec = LineageCursorCodec.from_secret(secret)
            app.state.lineage_cursor_codec = codec
        if getattr(app.state, "lineage_service", None) is not None:
            return
        if settings.lineage_root is None:
            return
        from api.lineage_service import ArtifactLineageApiService

        app.state.lineage_service = ArtifactLineageApiService(
            root=settings.lineage_root, codec=codec
        )
    except Exception:
        app.state.lineage_service = None


def _attach_research_cultural_service(app: FastAPI) -> None:
    settings: Settings = app.state.settings
    if settings.research_matrix_root is None:
        return
    if getattr(app.state, "research_cultural_service", None) is not None:
        return
    from api.research_cultural_service import ResearchCulturalService

    app.state.research_cultural_service = ResearchCulturalService(
        settings.research_matrix_root
    )


def create_app(
    settings: Settings | None = None,
    database_factory: DatabaseFactory | None = None,
    *,
    simulation_manager: SimulationManager | None = None,
    attach_default_manager: bool = True,
) -> FastAPI:
    """Build the API. Logging is configured before application lifespan events."""
    resolved = settings if settings is not None else load_runtime_settings()
    configure_logging(resolved)
    log_bootstrap(resolved)
    app = FastAPI(
        title="Palimpsest",
        lifespan=_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.settings = resolved
    _attach_lineage_service(app)
    _attach_macro_society_reader(app)
    _attach_civilization_analytics_reader(app)
    _attach_organization_reader(app)
    _attach_formal_rule_reader(app)
    _attach_dispute_reader(app)
    _attach_evidence_testimony_reader(app)
    _attach_delegation_representation_reader(app)
    _attach_diplomacy_reader(app)
    _attach_organized_conflict_reader(app)
    _attach_borders_reader(app)
    _attach_migration_displacement_reader(app)
    _attach_inter_society_relations_reader(app)
    _attach_infrastructure_networks_reader(app)
    _attach_trade_networks_reader(app)
    _attach_supply_chain_reader(app)
    _attach_market_institutions_reader(app)
    _attach_emergent_prices_reader(app)
    _attach_accounting_ledgers_reader(app)
    _attach_economic_inequality_reader(app)
    _attach_social_mobility_reader(app)
    _attach_economic_cascades_reader(app)
    _attach_scientific_hypotheses_reader(app)
    _attach_scientific_replication_reader(app)
    _attach_scientific_models_reader(app)
    _attach_competing_theories_reader(app)
    _attach_scientific_institutions_reader(app)
    _attach_science_diffusion_reader(app)
    _attach_credit_relationships_reader(app)
    _attach_research_cultural_service(app)
    if getattr(app.state, "research_cultural_cursor_codec", None) is None:
        app.state.research_cultural_cursor_codec = CulturalCursorCodec.from_secret(
            secrets.token_bytes(32)
        )
    app.state.civilization_cursor_codec = CivilizationCursorCodec(
        None
        if resolved.civilization_cursor_key is None
        else resolved.civilization_cursor_key.get_secret_value().encode("utf-8")
    )
    app.state.database_factory = database_factory or create_database_resources
    app.state.attach_default_manager = attach_default_manager
    app.state.observer_v4_admission = ObserverAdmission(
        max_sessions=resolved.observer_max_stream_sessions,
        max_concurrent_reads=resolved.observer_max_concurrent_reads,
    )
    if simulation_manager is not None:
        app.state.simulation_manager = simulation_manager
    app.add_exception_handler(ApiError, _api_error_exception_handler)
    app.add_middleware(RequestIdMiddleware)
    app.include_router(health_router)
    app.include_router(simulations_router)
    app.include_router(branches_router)
    app.include_router(inspection_router)
    app.include_router(research_router)
    app.include_router(research_matrix_router)
    app.include_router(research_audit_router)
    app.include_router(research_reports_router)
    app.include_router(debugger_router)
    app.include_router(lineage_router)
    app.include_router(macro_society_router)
    app.include_router(civilization_analytics_router)
    app.include_router(organization_router)
    app.include_router(formal_rule_router)
    app.include_router(dispute_router)
    app.include_router(evidence_testimony_router)
    app.include_router(delegation_representation_router)
    app.include_router(diplomacy_router)
    app.include_router(organized_conflict_router)
    app.include_router(borders_router)
    app.include_router(migration_displacement_router)
    app.include_router(inter_society_relations_router)
    app.include_router(infrastructure_networks_router)
    app.include_router(trade_networks_router)
    app.include_router(supply_chains_router)
    app.include_router(market_institutions_router)
    app.include_router(emergent_prices_router)
    app.include_router(accounting_ledgers_router)
    app.include_router(economic_inequality_router)
    app.include_router(social_mobility_router)
    app.include_router(economic_cascades_router)
    app.include_router(scientific_hypotheses_router)
    app.include_router(replication_router)
    app.include_router(scientific_models_router)
    app.include_router(competing_theories_router)
    app.include_router(scientific_institutions_router)
    app.include_router(science_diffusion_router)
    app.include_router(credit_relationships_router)
    app.include_router(replay_router)
    app.include_router(streams_router)
    app.include_router(observer_router)
    app.include_router(observer_v4_router)
    app.include_router(observer_diplomacy_conflict_router)
    app.include_router(observer_economy_router)
    app.include_router(observer_institutions_router)
    app.include_router(observer_culture_router)
    app.include_router(observer_comparison_router)
    app.include_router(observer_research_modes_router)
    app.include_router(civilization_router)
    app.include_router(observer_stream_router)
    app.include_router(version_router)
    # Research UI precedes the presentation catch-all at `/`.
    mount_research_ui(app, resolved)
    mount_presentation(app, resolved)
    return app
