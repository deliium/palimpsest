"""HTTP route modules."""

from api.routes.accounting_ledgers import router as accounting_ledgers_router
from api.routes.borders import router as borders_router
from api.routes.branches import router as branches_router
from api.routes.civilization import router as civilization_router
from api.routes.civilization_analytics import (
    router as civilization_analytics_router,
)
from api.routes.competing_theories import router as competing_theories_router
from api.routes.credit_relationships import (
    router as credit_relationships_router,
)
from api.routes.debugger import router as debugger_router
from api.routes.delegation_representation import (
    router as delegation_representation_router,
)
from api.routes.diplomacy import router as diplomacy_router
from api.routes.dispute import router as dispute_router
from api.routes.economic_cascades import router as economic_cascades_router
from api.routes.economic_inequality import router as economic_inequality_router
from api.routes.emergent_prices import router as emergent_prices_router
from api.routes.evidence_testimony import router as evidence_testimony_router
from api.routes.formal_rule import router as formal_rule_router
from api.routes.health import router as health_router
from api.routes.infrastructure_networks import (
    router as infrastructure_networks_router,
)
from api.routes.inspection import research_router as research_router
from api.routes.inspection import router as inspection_router
from api.routes.inter_society_relations import (
    router as inter_society_relations_router,
)
from api.routes.lineage import router as lineage_router
from api.routes.macro_society import router as macro_society_router
from api.routes.market_institutions import (
    router as market_institutions_router,
)
from api.routes.migration_displacement import (
    router as migration_displacement_router,
)
from api.routes.observer import router as observer_router
from api.routes.observer_comparison import router as observer_comparison_router
from api.routes.observer_culture import router as observer_culture_router
from api.routes.observer_diplomacy_conflict import (
    router as observer_diplomacy_conflict_router,
)
from api.routes.observer_economy import router as observer_economy_router
from api.routes.observer_institutions import router as observer_institutions_router
from api.routes.observer_research_modes import (
    router as observer_research_modes_router,
)
from api.routes.observer_stream import router as observer_stream_router
from api.routes.observer_v4 import router as observer_v4_router
from api.routes.organization import router as organization_router
from api.routes.organized_conflict import router as organized_conflict_router
from api.routes.replay import router as replay_router
from api.routes.replication import router as replication_router
from api.routes.research_audit import router as research_audit_router
from api.routes.research_matrix import router as research_matrix_router
from api.routes.research_reports import router as research_reports_router
from api.routes.science_diffusion import router as science_diffusion_router
from api.routes.scientific_hypotheses import (
    router as scientific_hypotheses_router,
)
from api.routes.scientific_institutions import (
    router as scientific_institutions_router,
)
from api.routes.scientific_models import router as scientific_models_router
from api.routes.simulations import router as simulations_router
from api.routes.social_mobility import router as social_mobility_router
from api.routes.streams import router as streams_router
from api.routes.supply_chains import router as supply_chains_router
from api.routes.trade_networks import (
    router as trade_networks_router,
)
from api.routes.version import router as version_router

__all__ = [
    "accounting_ledgers_router",
    "borders_router",
    "branches_router",
    "civilization_analytics_router",
    "civilization_router",
    "competing_theories_router",
    "credit_relationships_router",
    "debugger_router",
    "delegation_representation_router",
    "diplomacy_router",
    "dispute_router",
    "economic_cascades_router",
    "economic_inequality_router",
    "emergent_prices_router",
    "evidence_testimony_router",
    "formal_rule_router",
    "health_router",
    "infrastructure_networks_router",
    "inspection_router",
    "inter_society_relations_router",
    "lineage_router",
    "macro_society_router",
    "market_institutions_router",
    "migration_displacement_router",
    "observer_comparison_router",
    "observer_culture_router",
    "observer_diplomacy_conflict_router",
    "observer_economy_router",
    "observer_institutions_router",
    "observer_research_modes_router",
    "observer_router",
    "observer_stream_router",
    "observer_v4_router",
    "organization_router",
    "organized_conflict_router",
    "replay_router",
    "replication_router",
    "research_audit_router",
    "research_matrix_router",
    "research_reports_router",
    "research_router",
    "science_diffusion_router",
    "scientific_hypotheses_router",
    "scientific_institutions_router",
    "scientific_models_router",
    "simulations_router",
    "social_mobility_router",
    "streams_router",
    "supply_chains_router",
    "trade_networks_router",
    "version_router",
]
