"""Closed V4-67 case registry.

The registry is the single source of truth for case, variant, check and lane
coverage.  It contains no execution callbacks and no simulator schema fields:
config builders and native fixtures are referenced by stable IDs and resolved by
the execution adapter.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from experiments.open_ended_benchmark_models import (
    AUTONOMOUS_HORIZON_TICKS,
    CONTROLLED_HORIZON_TICKS,
    HISTORY_HORIZON_TICKS,
    OPEN_ENDED_HISTORY_CASE_ID,
    OPEN_ENDED_SUITE_ID,
    OPEN_ENDED_SUITE_VERSION,
    OpenEndedAssignment,
    OpenEndedAuthority,
    OpenEndedCaseSpec,
    OpenEndedCheckDefinition,
    OpenEndedDomain,
    OpenEndedExecutionPolicy,
    OpenEndedLane,
    OpenEndedRegistry,
    OpenEndedSourceKind,
    OpenEndedVariant,
)

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.open_ended_benchmark_suite"
)

# A controlled horizon may be tightened when the native mechanism has a hard
# bounded ledger.  ``theory-prediction`` runs both competing-theory and
# scientific-model ledgers; the latter caps revision records, so the control is
# kept below that native bound rather than crashing the run.
_CONTROLLED_HORIZON_OVERRIDES: Final[Mapping[str, int]] = {
    "theory-prediction": 96,
}

_CheckRow = tuple[
    str,
    OpenEndedAuthority,
    OpenEndedSourceKind,
    str,
    bool,
]


def _check(
    case_id: str,
    suffix: str,
    authority: OpenEndedAuthority,
    source_kind: OpenEndedSourceKind,
    description: str,
    *,
    negative: bool = False,
    capture: bool = False,
) -> OpenEndedCheckDefinition:
    return OpenEndedCheckDefinition(
        check_id=f"{case_id}-{suffix}",
        case_id=case_id,
        authority=authority,
        source_kind=source_kind,
        description=description,
        requires_capture=capture,
        negative_control=negative,
    )


def _variant(
    case_id: str,
    suffix: str,
    lane: OpenEndedLane,
    policy: OpenEndedExecutionPolicy,
    fixture_id: str,
    horizon: int,
    checks: tuple[str, ...],
    *,
    negatives: tuple[str, ...] = (),
    declared: str | None = None,
) -> OpenEndedVariant:
    return OpenEndedVariant(
        variant_id=suffix,
        lane=lane,
        execution_policy=policy,
        fixture_id=fixture_id,
        config_builder_id=f"builder-{case_id}-{suffix}",
        opportunity_id=f"opportunity-{case_id}-{suffix}",
        horizon_ticks=horizon,
        required_checks=checks,
        negative_controls=negatives,
        declared_treatment=declared,
    )


def _case(
    *,
    case_id: str,
    domain: OpenEndedDomain,
    title: str,
    checks: tuple[_CheckRow, ...],
    required_specs: tuple[str, ...],
    required_modes: tuple[str, ...],
    required_flags: tuple[str, ...],
    comparison_axis: str,
    non_goals: tuple[str, ...],
    declared: tuple[tuple[str, str], ...] = (),
    history: bool = False,
) -> tuple[OpenEndedCaseSpec, tuple[OpenEndedCheckDefinition, ...]]:
    definitions = tuple(
        _check(
            case_id,
            suffix,
            authority,
            source_kind,
            description,
            negative=negative,
        )
        for suffix, authority, source_kind, description, negative in checks
    )
    check_ids = tuple(item.check_id for item in definitions)
    negatives = tuple(item.check_id for item in definitions if item.negative_control)
    if history:
        variants: tuple[OpenEndedVariant, ...] = (
            _variant(
                case_id,
                "autonomous",
                OpenEndedLane.RESEARCH,
                OpenEndedExecutionPolicy.AUTONOMOUS,
                f"fixture-{case_id}-autonomous",
                HISTORY_HORIZON_TICKS,
                check_ids,
                negatives=negatives,
            ),
        )
    else:
        variants = (
            _variant(
                case_id,
                "controlled",
                OpenEndedLane.MECHANISM,
                OpenEndedExecutionPolicy.MECHANISM,
                f"fixture-{case_id}-controlled",
                _CONTROLLED_HORIZON_OVERRIDES.get(
                    case_id, CONTROLLED_HORIZON_TICKS
                ),
                check_ids,
                negatives=negatives,
            ),
            _variant(
                case_id,
                "autonomous",
                OpenEndedLane.RESEARCH,
                OpenEndedExecutionPolicy.AUTONOMOUS,
                f"fixture-{case_id}-autonomous",
                AUTONOMOUS_HORIZON_TICKS,
                check_ids,
                negatives=negatives,
            ),
        )
        variants += tuple(
            _variant(
                case_id,
                variant_id,
                OpenEndedLane.RESEARCH,
                OpenEndedExecutionPolicy.DECLARED_TREATMENT,
                f"fixture-{case_id}-{variant_id}",
                AUTONOMOUS_HORIZON_TICKS,
                check_ids,
                negatives=negatives,
                declared=treatment,
            )
            for variant_id, treatment in declared
        )
    spec = OpenEndedCaseSpec(
        case_id=case_id,
        domain=domain,
        title=title,
        variants=variants,
        required_specs=required_specs,
        required_modes=required_modes,
        required_flags=required_flags,
        comparison_axis=comparison_axis,
        non_goals=non_goals,
        integration_case=history,
    )
    return spec, definitions


_ORG = OpenEndedAuthority.OWNER_SCOPED
_OBJ = OpenEndedAuthority.OBJECTIVE_WORLD
_ANA = OpenEndedAuthority.DETACHED_ANALYSIS
_PRES = OpenEndedAuthority.PRESENTATION_ONLY
_EVENT = OpenEndedSourceKind.OBJECTIVE_EVENT
_REPLAY = OpenEndedSourceKind.REPLAY
_LEDGER = OpenEndedSourceKind.OWNER_LEDGER
_ANALYSIS = OpenEndedSourceKind.ANALYTICAL_REPORT
_CAPTURE = OpenEndedSourceKind.CAPTURE
_BROWSER = OpenEndedSourceKind.BROWSER
_AUDIT = OpenEndedSourceKind.AUDIT

_CASE_TABLE: Final[
    tuple[
        tuple[Mapping[str, object], tuple[_CheckRow, ...]],
        ...,
    ]
] = (
    (
        dict(
            case_id="organization-growth",
            domain=OpenEndedDomain.ORGANIZATIONS,
            title="Emergent large organization",
            required_specs=("organizations",),
            required_modes=("organization_concept_mode",),
            required_flags=("organizations",),
            comparison_axis="candidate size and independently evidenced contributors",
            non_goals=("global roster", "organization actor", "duplicated-root credit"),
        ),
        (
            (
                "qualifies",
                _ANA,
                _ANALYSIS,
                "Candidate qualifies from multiple owners",
                False,
            ),
            (
                "contributors",
                _ANA,
                _CAPTURE,
                "Largest candidate reports >=8 distinct evidenced contributors",
                False,
            ),
            (
                "no-global-roster",
                _OBJ,
                _EVENT,
                "No global roster or organization actor controls physics",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="organization-decision",
            domain=OpenEndedDomain.ORGANIZATIONS,
            title="Collective decision with partial non-compliance",
            required_specs=("organizations",),
            required_modes=("organization_concept_mode",),
            required_flags=("organizations",),
            comparison_axis="proposal, implementation and explicit refusal",
            non_goals=("organization will", "binding resolution", "silence as refusal"),
        ),
        (
            ("proposal", _ORG, _LEDGER, "Proposal and positions are retained", False),
            (
                "implementation",
                _OBJ,
                _EVENT,
                "Individual implementation receipt is retained separately",
                False,
            ),
            (
                "no-admission-grant",
                _OBJ,
                _EVENT,
                "Proposal alone grants no admission or physical authority",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="organization-representation",
            domain=OpenEndedDomain.ORGANIZATIONS,
            title="Disputed representation",
            required_specs=("organizations", "formal_rules"),
            required_modes=("organization_concept_mode", "formal_rule_mode"),
            required_flags=("organizations", "formal_rules"),
            comparison_axis="recognition, endorsement and objection",
            non_goals=("global representative", "binding mandate", "legitimacy score"),
        ),
        (
            (
                "dispute",
                _ORG,
                _LEDGER,
                "Competing representatives remain disputed",
                False,
            ),
            ("objection", _ORG, _LEDGER, "Unsupported legitimacy is retained", False),
            (
                "no-legitimacy-grant",
                _OBJ,
                _EVENT,
                "Unsupported representation confers no physical authority",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="organization-continuity",
            domain=OpenEndedDomain.ORGANIZATIONS,
            title="Organization succession, split and merger",
            required_specs=(
                "organizations",
                "generational_run",
                "population_lifecycle",
            ),
            required_modes=("organization_concept_mode",),
            required_flags=("organizations", "generational_population"),
            comparison_axis="forward-only lineage across changing cohorts",
            non_goals=(
                "legitimacy inheritance",
                "shared-root continuity",
                "forced merger",
            ),
        ),
        (
            (
                "succession",
                _ANA,
                _ANALYSIS,
                "Successor binds to retained lifecycle evidence",
                False,
            ),
            (
                "split-merge",
                _ANA,
                _ANALYSIS,
                "Split and merger are distinguished",
                False,
            ),
            (
                "no-legacy-transfer",
                _OBJ,
                _EVENT,
                "Continuity transfers no legitimacy or physical authority",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="formalized-norm",
            domain=OpenEndedDomain.RULES,
            title="Formalized norm across generations",
            required_specs=("formal_rules", "generational_run"),
            required_modes=("formal_rule_mode",),
            required_flags=("formal_rules", "generational_population"),
            comparison_axis="ordered rule stages and revision lineage",
            non_goals=("world law", "automatic compliance", "majority precedence"),
        ),
        (
            ("stages", _ORG, _LEDGER, "Native ordered rule stages are retained", False),
            (
                "revision",
                _ORG,
                _LEDGER,
                "Parent revision lineage and old version stay retained",
                False,
            ),
            (
                "social-not-physical",
                _OBJ,
                _EVENT,
                "Feasible prohibited act resolves; impossible act stays impossible",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="contract-dispute",
            domain=OpenEndedDomain.RULES,
            title="Disputed contract and voluntary resolution",
            required_specs=("legal_disputes", "structured_commitments"),
            required_modes=("dispute_mode", "mediation_mode"),
            required_flags=("legal_disputes",),
            comparison_axis="claims, proposals and independent follow-through",
            non_goals=("court", "binding verdict", "forced transfer"),
        ),
        (
            (
                "claims",
                _ORG,
                _LEDGER,
                "Contested commitments and proposals are retained",
                False,
            ),
            (
                "follow-through",
                _OBJ,
                _EVENT,
                "Independently selected follow-through is retained",
                False,
            ),
            (
                "no-enforcement",
                _OBJ,
                _EVENT,
                "No binding enforcement or forced transfer occurs",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="fallible-evidence",
            domain=OpenEndedDomain.RULES,
            title="Contradictory testimony and inaccurate record",
            required_specs=("legal_disputes", "durable_records"),
            required_modes=("evidence_mode",),
            required_flags=("legal_disputes", "cultural_historical_memory"),
            comparison_axis="delivery, interpretation and objective alignment",
            non_goals=(
                "truth oracle",
                "shared-root corroboration",
                "text rewriting fact",
            ),
        ),
        (
            (
                "delivery",
                _ORG,
                _LEDGER,
                "Genuine delivery and interpretations are retained",
                False,
            ),
            (
                "inaccurate-record",
                _ORG,
                _LEDGER,
                "Inaccurate record is cited yet does not rewrite the committed fact",
                False,
            ),
            (
                "shared-root",
                _ORG,
                _LEDGER,
                "Shared-root retelling is not independent corroboration",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="diplomacy-treaty",
            domain=OpenEndedDomain.INTER_SOCIETY,
            title="Diplomacy, treaty and violation",
            required_specs=("diplomacy", "regions_migration"),
            required_modes=("diplomacy_mode",),
            required_flags=("diplomacy", "multi_polity_migration"),
            comparison_axis="delivery, treaty version and violation observation",
            non_goals=(
                "magical enforcement",
                "physical rollback",
                "automatic alliance",
            ),
        ),
        (
            (
                "declarations",
                _ORG,
                _LEDGER,
                "Attributed delivery and treaty declarations are retained",
                False,
            ),
            (
                "violation",
                _ORG,
                _LEDGER,
                "Violation observation is actor-attributed",
                False,
            ),
            (
                "no-magic-enforcement",
                _OBJ,
                _EVENT,
                "Contradictory feasible action is admitted without rollback",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="contested-border",
            domain=OpenEndedDomain.INTER_SOCIETY,
            title="Contested border and overlapping claims",
            required_specs=("organizations", "regions_migration"),
            required_modes=("territorial_claim_mode",),
            required_flags=("organizations", "multi_polity_migration"),
            comparison_axis="claim, agreement, use and analytical boundary",
            non_goals=("objective border", "country owner", "claim as permission"),
        ),
        (
            ("claims", _ORG, _LEDGER, "Overlapping attributed claims coexist", False),
            ("use", _OBJ, _EVENT, "Observable use is separate from claim", False),
            (
                "no-world-power",
                _OBJ,
                _EVENT,
                "Claim grants no world power or access permission",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="conflict-ceasefire",
            domain=OpenEndedDomain.INTER_SOCIETY,
            title="Organized conflict and ceasefire",
            required_specs=("organized_conflict", "diplomacy"),
            required_modes=("organized_conflict_mode",),
            required_flags=("organized_conflict", "diplomacy"),
            comparison_axis="committed contest actions versus declarations",
            non_goals=("declaration-only conflict", "forced peace", "war threshold"),
        ),
        (
            (
                "actions",
                _OBJ,
                _EVENT,
                "Conflict requires committed agent actions",
                False,
            ),
            (
                "ceasefire",
                _ORG,
                _LEDGER,
                "Ceasefire declaration is separate from behavior",
                False,
            ),
            (
                "no-declaration-conflict",
                _ANA,
                _ANALYSIS,
                "Speech alone is rejected as conflict evidence",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="migration-contact",
            domain=OpenEndedDomain.INTER_SOCIETY,
            title="Mass migration and cultural contact",
            required_specs=("regions_migration", "cultural_contact"),
            required_modes=("regional_migration_mode",),
            required_flags=("multi_polity_migration",),
            comparison_axis="journeys, arrivals and post-arrival contact",
            non_goals=("automatic integration", "proximity exchange", "refugee status"),
        ),
        (
            (
                "journeys",
                _OBJ,
                _EVENT,
                "Completed journeys and distinct arrivals are retained",
                False,
            ),
            (
                "mass-window",
                _ANA,
                _ANALYSIS,
                "Mass movement uses >=8 arrivals in a 32-boundary window",
                False,
            ),
            (
                "no-auto-integration",
                _ORG,
                _LEDGER,
                "Proximity creates no automatic integration or exchange",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="trade-supply",
            domain=OpenEndedDomain.ECONOMY,
            title="Persistent trade route and multi-stage supply chain",
            required_specs=("resource_exchange_profile", "regions_migration"),
            required_modes=("exchange_mode",),
            required_flags=("infrastructure_networks", "multi_polity_migration"),
            comparison_axis="transfer legs and adjacent-window persistence",
            non_goals=("central router", "quota", "single exchange as route"),
        ),
        (
            ("legs", _OBJ, _EVENT, "Both exact transfer legs are retained", False),
            (
                "persistence",
                _ANA,
                _ANALYSIS,
                "Persistence holds in at least two adjacent windows",
                False,
            ),
            (
                "no-single-exchange",
                _ANA,
                _ANALYSIS,
                "One isolated exchange is not a route and stock alone is not supply",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="market-price",
            domain=OpenEndedDomain.ECONOMY,
            title="Market-like gathering and subjective prices",
            required_specs=("markets_credit", "subjective_valuation"),
            required_modes=("market_mode", "price_mode"),
            required_flags=("markets_credit",),
            comparison_axis="gatherings, reservations and actual transfers",
            non_goals=("universal price", "money requirement", "market as permission"),
        ),
        (
            (
                "gatherings",
                _ANA,
                _ANALYSIS,
                "Market-like gatherings are reconstructed",
                False,
            ),
            (
                "prices",
                _ORG,
                _LEDGER,
                "Differing reservations and price expectations are attributed",
                False,
            ),
            (
                "no-universal-price",
                _OBJ,
                _EVENT,
                "Exchange proceeds without money or a universal price",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="credit-accounting",
            domain=OpenEndedDomain.ECONOMY,
            title="Credit, default and accounting records",
            required_specs=(
                "markets_credit",
                "structured_commitments",
                "durable_records",
            ),
            required_modes=("credit_mode", "accounting_mode"),
            required_flags=("markets_credit", "cultural_historical_memory"),
            comparison_axis="promise, transfer, default and written entry",
            non_goals=("engine collection", "minted balance", "record as truth"),
        ),
        (
            (
                "promises",
                _ORG,
                _LEDGER,
                "Promises and executed transfers are separate",
                False,
            ),
            (
                "default",
                _ORG,
                _LEDGER,
                "Missed due window is retained as a reported default",
                False,
            ),
            (
                "record-not-truth",
                _ORG,
                _LEDGER,
                "Inaccurate accounting entry does not create a balance or truth",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="distribution-mobility",
            domain=OpenEndedDomain.ECONOMY,
            title="Inequality development and intergenerational mobility",
            required_specs=("generational_run", "population_lifecycle", "kinship"),
            required_modes=("kinship_mode",),
            required_flags=("generational_population", "kinship_inheritance"),
            comparison_axis="declared channels and eligible cohort links",
            non_goals=(
                "composite wealth score",
                "automatic inheritance",
                "spurious rank change",
            ),
        ),
        (
            (
                "channels",
                _ANA,
                _ANALYSIS,
                "Distribution is measured from declared channels",
                False,
            ),
            (
                "mobility",
                _ANA,
                _ANALYSIS,
                "Mobility uses eligible qualified cohort links",
                False,
            ),
            (
                "no-spurious-mobility",
                _ANA,
                _ANALYSIS,
                "Changed rank denominators do not create mobility",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="economic-cascade",
            domain=OpenEndedDomain.ECONOMY,
            title="Disruption cascade",
            required_specs=("infrastructure_networks", "generative_cascades"),
            required_modes=("cascade_mode",),
            required_flags=("infrastructure_networks",),
            comparison_axis="route endpoint versus downstream dependency evidence",
            non_goals=(
                "cross-run attribution",
                "severity score",
                "hypothetical as observed",
            ),
            declared=(("declared-route-closure", "route-closure@1"),),
        ),
        (
            (
                "route-endpoint",
                _OBJ,
                _EVENT,
                "Native route closure endpoint is verified",
                False,
            ),
            (
                "downstream",
                _ANA,
                _ANALYSIS,
                "Downstream cascade uses eligible dependency evidence",
                False,
            ),
            (
                "observed-vs-hypothetical",
                _ANA,
                _ANALYSIS,
                "Observed and hypothetical coverage stay distinct",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="hypothesis-experiment",
            domain=OpenEndedDomain.SCIENCE,
            title="Hypothesis and experiment",
            required_specs=("science", "bounded_experimentation"),
            required_modes=("science_mode",),
            required_flags=("science",),
            comparison_axis="hypothesis, committed trial and observed outcome",
            non_goals=("trial as proof", "truth oracle", "outcome-aware stopping"),
        ),
        (
            (
                "source",
                _ORG,
                _LEDGER,
                "Hypothesis source and prior confidence are retained",
                False,
            ),
            ("trial", _OBJ, _EVENT, "Ordinary local trial is committed", False),
            (
                "outcome",
                _ORG,
                _LEDGER,
                "Eligible observed outcome is timed and attributed",
                False,
            ),
        ),
    ),
    (
        dict(
            case_id="replication-measurement",
            domain=OpenEndedDomain.SCIENCE,
            title="Independent replication and measurement error",
            required_specs=("science", "measurement_instruments"),
            required_modes=("replication_mode", "measurement_mode"),
            required_flags=("science",),
            comparison_axis="independent design roots and detached physical reference",
            non_goals=(
                "shared-root corroboration",
                "ground truth to owners",
                "hidden error",
            ),
        ),
        (
            (
                "roots",
                _ORG,
                _LEDGER,
                "Distinct design roots and conditions are retained",
                False,
            ),
            (
                "error",
                _ANA,
                _ANALYSIS,
                "Measurement error is quantified against detached reference",
                False,
            ),
            ("conflict", _ORG, _LEDGER, "Conflicting results remain retained", False),
        ),
    ),
    (
        dict(
            case_id="theory-prediction",
            domain=OpenEndedDomain.SCIENCE,
            title="Competing theories and predictive model comparison",
            required_specs=("science", "predictive_world_model"),
            required_modes=("theory_mode", "model_mode"),
            required_flags=("science", "predictive_world_model"),
            comparison_axis="frozen forecasts on a shared eligible denominator",
            non_goals=("popularity as accuracy", "rewritten forecast", "single winner"),
        ),
        (
            (
                "frozen",
                _ORG,
                _LEDGER,
                "Original predictions are frozen before targets",
                False,
            ),
            (
                "accuracy",
                _ANA,
                _ANALYSIS,
                "Predictions compare on their shared eligible denominator",
                False,
            ),
            (
                "wrong-retained",
                _ORG,
                _LEDGER,
                "Wrong and unresolved predictions remain visible",
                False,
            ),
        ),
    ),
    (
        dict(
            case_id="knowledge-institution",
            domain=OpenEndedDomain.SCIENCE,
            title="Knowledge diffusion and science-like institution",
            required_specs=("science", "knowledge_genealogy", "generational_run"),
            required_modes=("teaching_mode", "science_mode"),
            required_flags=(
                "science",
                "generational_population",
                "cultural_historical_memory",
            ),
            comparison_axis="transmission, recurrence and analytical practice",
            non_goals=("institution actor", "guaranteed uptake", "seeded label"),
        ),
        (
            (
                "transmission",
                _ORG,
                _LEDGER,
                "Independent transmission evidence is retained",
                False,
            ),
            (
                "recurrence",
                _ANA,
                _ANALYSIS,
                "Practice recurrence is detected analytically",
                False,
            ),
            (
                "no-actor",
                _OBJ,
                _EVENT,
                "No intentional institutional actor exists",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="epidemic-visibility",
            domain=OpenEndedDomain.DISEASE,
            title="Hidden objective disease spread",
            required_specs=("disease_mechanics",),
            required_modes=("medical_mode",),
            required_flags=("epidemics",),
            comparison_axis="replayed net transitions versus owner-visible cues",
            non_goals=(
                "public infection state",
                "diagnosis from cue",
                "unknown as uninfected",
            ),
        ),
        (
            (
                "replay",
                _OBJ,
                _REPLAY,
                "Replay verifies objective net transitions",
                False,
            ),
            (
                "owner-cues",
                _ORG,
                _LEDGER,
                "Owner projection contains only valid native cues",
                False,
            ),
            (
                "hidden-state-isolation",
                _PRES,
                _BROWSER,
                "Equal visible input with different hidden state is indistinguishable",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="medical-learning",
            domain=OpenEndedDomain.DISEASE,
            title="Medical belief, interventions and scientific learning",
            required_specs=("disease_mechanics", "medical_beliefs"),
            required_modes=("medical_mode",),
            required_flags=("epidemics",),
            comparison_axis="admitted actions, outcomes and attributed revisions",
            non_goals=(
                "guaranteed correctness",
                "hidden-label export",
                "forced agreement",
            ),
        ),
        (
            (
                "actions",
                _OBJ,
                _EVENT,
                "Effective and ineffective intervention actions are admitted",
                False,
            ),
            (
                "revision",
                _ORG,
                _LEDGER,
                "Belief revision is attributed to observed evidence",
                False,
            ),
            (
                "no-truth-export",
                _PRES,
                _BROWSER,
                "Hidden labels never reach owner or agent view",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="renewal-overdraw",
            domain=OpenEndedDomain.ECOLOGY,
            title="Renewable resource use and overexploitation",
            required_specs=("ecological_resources",),
            required_modes=("ecology_mode",),
            required_flags=("ecological_feedback",),
            comparison_axis="stock traces under light and heavy withdrawal",
            non_goals=(
                "belief changes stock",
                "species model",
                "carrying capacity policy",
            ),
        ),
        (
            (
                "stock-trace",
                _OBJ,
                _REPLAY,
                "Stock, damage, drop and recovery traces use exact stock IDs",
                False,
            ),
            (
                "recovery",
                _ANA,
                _ANALYSIS,
                "Recovery and continued degradation use prespecified windows",
                False,
            ),
            (
                "belief-no-effect",
                _OBJ,
                _EVENT,
                "A belief alone never changes stock",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="commons-response",
            domain=OpenEndedDomain.ECOLOGY,
            title="Commons dilemma and governance attempt",
            required_specs=("commons_governance", "ecological_resources"),
            required_modes=("commons_mode",),
            required_flags=("ecological_feedback", "formal_rules"),
            comparison_axis="pressure, declarations, uptake and recovery",
            non_goals=("policy authority", "forced rest", "sanction executor"),
        ),
        (
            ("pressure", _OBJ, _REPLAY, "Native stock pressure is verified", False),
            (
                "declarations",
                _ORG,
                _LEDGER,
                "Governance declarations and uptake are separate",
                False,
            ),
            (
                "no-forced-rest",
                _OBJ,
                _EVENT,
                "Rules neither force rest nor physically restrict access",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="disaster-infrastructure",
            domain=OpenEndedDomain.SHOCKS,
            title="Disaster and infrastructure loss",
            required_specs=("disasters", "infrastructure_networks"),
            required_modes=("disaster_mode",),
            required_flags=("disasters", "infrastructure_networks"),
            comparison_axis="physical loss and route/service change",
            non_goals=(
                "analytical failure as loss",
                "scripted response",
                "magic rebuild",
            ),
            declared=(("declared-infrastructure-removal", "infrastructure-removal@1"),),
        ),
        (
            (
                "loss",
                _OBJ,
                _REPLAY,
                "Physical loss is replayed from native mechanics",
                False,
            ),
            (
                "route-change",
                _OBJ,
                _EVENT,
                "Route or service change is observed separately",
                False,
            ),
            (
                "no-analytical-flag",
                _ANA,
                _ANALYSIS,
                "Analytical failure flags never substitute for physical loss",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="shock-knowledge-loss",
            domain=OpenEndedDomain.SHOCKS,
            title="Knowledge loss and institutional discontinuity",
            required_specs=("generative_records", "generational_run"),
            required_modes=("institution_mode",),
            required_flags=("cultural_historical_memory", "generational_population"),
            comparison_axis="object loss versus knowledge availability",
            non_goals=(
                "record as knowledge",
                "gap bridging",
                "downstream attribution across runs",
            ),
            declared=(
                ("declared-archive-loss", "archive-loss@1"),
                ("declared-technology-source", "technology-source@1"),
            ),
        ),
        (
            ("object", _OBJ, _REPLAY, "Actual object loss is replayed", False),
            (
                "knowledge",
                _ANA,
                _ANALYSIS,
                "Knowledge availability is measured separately",
                False,
            ),
            (
                "coverage",
                _ANA,
                _ANALYSIS,
                "Weak sampling yields an explicit coverage gap",
                True,
            ),
        ),
    ),
    (
        dict(
            case_id="fragmentation-recovery",
            domain=OpenEndedDomain.SHOCKS,
            title="Resilience, fragmentation and successor society",
            required_specs=("disasters", "societal_resilience"),
            required_modes=("resilience_mode",),
            required_flags=("disasters",),
            comparison_axis="shock panels versus fragmentation and successor evidence",
            non_goals=("collapse event", "magic transition", "scalar winner"),
            declared=(("declared-scheduled-shock", "scheduled-shock@1"),),
        ),
        (
            (
                "panels",
                _ANA,
                _ANALYSIS,
                "Resilience panels are emitted separately",
                False,
            ),
            (
                "successor",
                _ANA,
                _ANALYSIS,
                "Recovery and successor evidence use compatible history",
                False,
            ),
            (
                "no-magic-collapse",
                _OBJ,
                _EVENT,
                "No collapse state transition exists",
                True,
            ),
        ),
    ),
)


_HISTORY_CASE: Final[tuple[OpenEndedCaseSpec, tuple[OpenEndedCheckDefinition, ...]]] = (
    _case(
        case_id=OPEN_ENDED_HISTORY_CASE_ID,
        domain=OpenEndedDomain.HISTORY,
        title="Long-horizon multi-society composition",
        checks=(
            (
                "horizon",
                _OBJ,
                _REPLAY,
                "1,024 finalized physical ticks are replay-backed",
                False,
            ),
            (
                "coverage",
                _ANA,
                _CAPTURE,
                "Cohort, route and window coverage are complete",
                False,
            ),
            (
                "no-scripted-macro",
                _OBJ,
                _EVENT,
                "No named macro outcome is preseeded or required",
                True,
            ),
        ),
        required_specs=(
            "generational_run",
            "population_lifecycle",
            "regions_migration",
            "disasters",
            "organizations",
            "formal_rules",
            "diplomacy",
            "markets_credit",
            "science",
        ),
        required_modes=(
            "organization_concept_mode",
            "formal_rule_mode",
            "diplomacy_mode",
            "market_mode",
            "science_mode",
        ),
        required_flags=(
            "generational_population",
            "multi_polity_migration",
            "organizations",
            "formal_rules",
            "diplomacy",
            "markets_credit",
            "science",
            "epidemics",
            "ecological_feedback",
            "disasters",
        ),
        comparison_axis="long-running trajectory with legal structural nulls",
        non_goals=("required war", "required statehood", "required collapse"),
        history=True,
    )
)


@dataclass(frozen=True, slots=True)
class _RegistryBundle:
    registry: OpenEndedRegistry


def _build_registry() -> OpenEndedRegistry:
    cases: list[OpenEndedCaseSpec] = []
    checks: list[OpenEndedCheckDefinition] = []
    for payload, check_rows in _CASE_TABLE:
        case, definitions = _case(checks=check_rows, **payload)  # type: ignore[arg-type]
        cases.append(case)
        checks.extend(definitions)
    history, history_checks = _HISTORY_CASE
    cases.append(history)
    checks.extend(history_checks)
    registry = OpenEndedRegistry(
        suite_id=OPEN_ENDED_SUITE_ID,
        suite_version=OPEN_ENDED_SUITE_VERSION,
        cases=tuple(sorted(cases, key=lambda case: case.case_id)),
        checks=tuple(sorted(checks, key=lambda check: check.check_id)),
    )
    _LOG.info(
        "open_ended_benchmark_registry_built case_count=%s controlled_count=%s "
        "check_count=%s suite_digest=%s",
        len(registry.cases),
        len([case for case in registry.cases if not case.integration_case]),
        len(registry.checks),
        registry.suite_digest()[:16],
    )
    return registry


_BUNDLE: Final[_RegistryBundle] = _RegistryBundle(registry=_build_registry())


def registry() -> OpenEndedRegistry:
    """Return the immutable closed registry."""
    return _BUNDLE.registry


def cases() -> tuple[OpenEndedCaseSpec, ...]:
    """Return every case in stable case-ID order."""
    return _BUNDLE.registry.cases


def registered_case_ids() -> tuple[str, ...]:
    """Return every closed case ID in stable order."""
    return tuple(case.case_id for case in _BUNDLE.registry.cases)


def controlled_case_ids() -> tuple[str, ...]:
    """Return the 27 controlled case groups only."""
    return tuple(
        case.case_id for case in _BUNDLE.registry.cases if not case.integration_case
    )


def get_case(case_id: str) -> OpenEndedCaseSpec:
    """Resolve one case or fail closed."""
    return _BUNDLE.registry.case(case_id)


def profile_assignments(
    profile: str,
    *,
    case_ids: tuple[str, ...] | None = None,
    seeds: tuple[int, ...] | None = None,
) -> tuple[OpenEndedAssignment, ...]:
    """Resolve a profile roster with optional closed selectors."""
    from experiments.open_ended_benchmark_models import OpenEndedProfile

    return _BUNDLE.registry.assignments(
        OpenEndedProfile(profile), case_ids=case_ids, seeds=seeds
    )


__all__ = [
    "cases",
    "controlled_case_ids",
    "get_case",
    "profile_assignments",
    "registered_case_ids",
    "registry",
]
