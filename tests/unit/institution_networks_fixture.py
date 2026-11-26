# mypy: ignore-errors
"""Test-only builders for institutional-network chain studies."""

from __future__ import annotations

from analysis.institution_networks_evidence import (
    InstitutionCoverageStatus,
    InstitutionLane,
    InstitutionLaneCoverage,
    InstitutionNetworkEvidence,
    InstitutionRequirementSupport,
    InstitutionRequirementWitness,
    InstitutionUse,
    derive_institution_network_token,
    derive_institution_use_key,
)
from experiments.institution_networks_evidence import (
    InstitutionOperatingBundle,
    InstitutionStudySpec,
)

ORG_ARCHIVE = "org-aaaaaaaaaaaaaaaa"
ORG_TEACHING = "org-bbbbbbbbbbbbbbbb"
ORG_PRODUCTION = "org-cccccccccccccccc"
ORG_MAINTENANCE = "org-dddddddddddddddd"
ORG_BACKUP = "org-eeeeeeeeeeeeeeee"

_RUN = "run-inet-chain"
_CFG = "cfg-inet-chain"

SLOT_ARCHIVE = "slot:archive"
SLOT_TEACHING = "slot:teaching"
SLOT_SKILLS = "slot:skills"
SLOT_MAINTENANCE = "slot:maintenance"


def _occ(*parts: str) -> str:
    return derive_institution_network_token("occurrence", *parts)


def _coverage(
    status: InstitutionCoverageStatus = InstitutionCoverageStatus.COMPLETE,
) -> tuple[InstitutionLaneCoverage, ...]:
    from analysis.institution_networks_evidence import InstitutionSourceCoverageReason

    rows = []
    for lane in InstitutionLane:
        if status is InstitutionCoverageStatus.COMPLETE:
            rows.append(
                InstitutionLaneCoverage(
                    lane=lane,
                    status=status,
                    reasons=(),
                    interval_start=0,
                    interval_end=96,
                )
            )
        else:
            rows.append(
                InstitutionLaneCoverage(
                    lane=lane,
                    status=status,
                    reasons=(InstitutionSourceCoverageReason.MISSING_SOURCE,),
                    interval_start=0,
                    interval_end=96,
                )
            )
    return tuple(rows)


def make_use(
    *,
    provider: str,
    consumer: str,
    lane: InstitutionLane,
    requirement_key: str,
    tick: int,
    tag: str,
) -> InstitutionUse:
    tokens = (_occ(tag, provider[-4:], consumer[-4:], str(tick)),)
    key = derive_institution_use_key(
        lane=lane,
        provider_id=provider,
        consumer_id=consumer,
        requirement_key=requirement_key,
        source_occurrence_ids=tokens,
    )
    return InstitutionUse(
        use_key=key,
        provider_id=provider,
        consumer_id=consumer,
        lane=lane,
        requirement_key=requirement_key,
        source_tokens=tokens,
        last_source_tick=tick,
        run_id=_RUN,
    )


def make_requirement(
    use: InstitutionUse,
    *,
    support: InstitutionRequirementSupport = (
        InstitutionRequirementSupport.OBSERVED_MISSING_INPUT
    ),
    tick: int | None = None,
) -> InstitutionRequirementWitness:
    denial = derive_institution_network_token(
        "witness", "denial", use.requirement_key, use.use_key
    )
    witness_key = derive_institution_network_token(
        "requirement",
        use.lane.value,
        use.consumer_id,
        use.requirement_key,
        support.value,
        use.use_key,
        denial,
    )
    return InstitutionRequirementWitness(
        witness_key=witness_key,
        consumer_id=use.consumer_id,
        lane=use.lane,
        requirement_key=use.requirement_key,
        support=support,
        compatible_use_key=use.use_key,
        denial_or_comparison_token=denial,
        source_tick=use.last_source_tick if tick is None else tick,
        run_id=_RUN,
    )


def chain_study(*, with_backup: bool = False) -> InstitutionStudySpec:
    inventory = (SLOT_ARCHIVE, SLOT_TEACHING, SLOT_SKILLS, SLOT_MAINTENANCE)
    bundles = (
        InstitutionOperatingBundle(
            node_id=ORG_TEACHING,
            indispensable_slot_keys=(SLOT_ARCHIVE,),
            outgoing_slot_keys=(SLOT_TEACHING,),
            workflow_assumptions=((SLOT_ARCHIVE, SLOT_TEACHING),),
        ),
        InstitutionOperatingBundle(
            node_id=ORG_PRODUCTION,
            indispensable_slot_keys=(SLOT_TEACHING,),
            outgoing_slot_keys=(SLOT_SKILLS,),
            workflow_assumptions=((SLOT_TEACHING, SLOT_SKILLS),),
        ),
        InstitutionOperatingBundle(
            node_id=ORG_MAINTENANCE,
            indispensable_slot_keys=(SLOT_SKILLS,),
            outgoing_slot_keys=(SLOT_MAINTENANCE,),
            workflow_assumptions=((SLOT_SKILLS, SLOT_MAINTENANCE),),
        ),
    )
    return InstitutionStudySpec(slot_inventory=inventory, bundles=bundles)


def chain_evidence(*, with_backup: bool = False) -> InstitutionNetworkEvidence:
    pairs = [
        (
            make_use(
                provider=ORG_ARCHIVE,
                consumer=ORG_TEACHING,
                lane=InstitutionLane.RECORDS,
                requirement_key=SLOT_ARCHIVE,
                tick=70,
                tag="archive",
            ),
            None,
        ),
        (
            make_use(
                provider=ORG_TEACHING,
                consumer=ORG_PRODUCTION,
                lane=InstitutionLane.SKILLS,
                requirement_key=SLOT_TEACHING,
                tick=72,
                tag="teach",
            ),
            None,
        ),
        (
            make_use(
                provider=ORG_PRODUCTION,
                consumer=ORG_MAINTENANCE,
                lane=InstitutionLane.SERVICES,
                requirement_key=SLOT_SKILLS,
                tick=74,
                tag="skills",
            ),
            None,
        ),
        (
            make_use(
                provider=ORG_MAINTENANCE,
                consumer=ORG_MAINTENANCE,
                lane=InstitutionLane.RESOURCES,
                requirement_key=SLOT_MAINTENANCE,
                tick=76,
                tag="maint-self",
            ),
            None,
        ),
    ]
    # Downstream maintenance consumes production skills as required.
    pairs[0] = (pairs[0][0], make_requirement(pairs[0][0], tick=60))
    pairs[1] = (pairs[1][0], make_requirement(pairs[1][0], tick=61))
    pairs[2] = (pairs[2][0], make_requirement(pairs[2][0], tick=62))
    uses = [pair[0] for pair in pairs]
    requirements = [pair[1] for pair in pairs if pair[1] is not None]
    if with_backup:
        backup = make_use(
            provider=ORG_BACKUP,
            consumer=ORG_TEACHING,
            lane=InstitutionLane.RECORDS,
            requirement_key=SLOT_ARCHIVE,
            tick=71,
            tag="backup",
        )
        uses.append(backup)
    return InstitutionNetworkEvidence(
        run_id=_RUN,
        config_fingerprint=_CFG,
        finalized_high_water_tick=96,
        lane_coverage=_coverage(),
        uses=tuple(uses),
        requirements=tuple(requirements),
        losses=(),
        actor_count=5,
        buffered_event_count=len(uses),
        attribution_row_count=0,
        paired_trial_count=0,
    )


def five_lane_used_evidence() -> InstitutionNetworkEvidence:
    uses = []
    for index, lane in enumerate(InstitutionLane):
        uses.append(
            make_use(
                provider=ORG_ARCHIVE,
                consumer=ORG_TEACHING,
                lane=lane,
                requirement_key=f"slot:{lane.value}",
                tick=70 + index,
                tag=lane.value,
            )
        )
    return InstitutionNetworkEvidence(
        run_id=_RUN,
        config_fingerprint=_CFG,
        finalized_high_water_tick=96,
        lane_coverage=_coverage(),
        uses=tuple(uses),
        requirements=(),
        losses=(),
        actor_count=2,
        buffered_event_count=len(uses),
        attribution_row_count=0,
        paired_trial_count=0,
    )
