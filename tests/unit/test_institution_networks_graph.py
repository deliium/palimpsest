# mypy: ignore-errors
"""Institution-network graph qualification tests."""

from __future__ import annotations

import pytest

from analysis.institution_networks import (
    InstitutionEdgeSupport,
    InstitutionProviderEligibility,
    InstitutionSlotQualification,
    build_institution_network,
)
from analysis.institution_networks_evidence import (
    InstitutionCoverageStatus,
    InstitutionLane,
    InstitutionLaneCoverage,
    InstitutionNetworkEvidence,
    InstitutionNetworkEvidenceError,
    InstitutionRequirementSupport,
    InstitutionRequirementWitness,
    InstitutionUse,
    derive_institution_network_token,
    derive_institution_use_key,
)

pytestmark = pytest.mark.unit

_ORG_A = "org-aaaaaaaaaaaaaaaa"
_ORG_B = "org-bbbbbbbbbbbbbbbb"
_ORG_C = "org-cccccccccccccccc"
_RUN = "run-graph"
_CFG = "cfg-graph"


def _occ(*parts: str) -> str:
    return derive_institution_network_token("occurrence", *parts)


def _coverage(
    status: InstitutionCoverageStatus = InstitutionCoverageStatus.COMPLETE,
) -> tuple[InstitutionLaneCoverage, ...]:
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
            from analysis.institution_networks_evidence import (
                InstitutionSourceCoverageReason,
            )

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


def _use(
    *,
    provider: str,
    consumer: str,
    lane: InstitutionLane,
    requirement_key: str,
    tick: int,
    sources: tuple[str, ...] | None = None,
) -> InstitutionUse:
    tokens = sources or (_occ(provider, consumer, str(tick)),)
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


def _requirement(
    use: InstitutionUse,
    *,
    support: InstitutionRequirementSupport = (
        InstitutionRequirementSupport.OBSERVED_MISSING_INPUT
    ),
    tick: int | None = None,
) -> InstitutionRequirementWitness:
    denial = derive_institution_network_token("witness", "denial", use.requirement_key)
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


def _evidence(
    uses: tuple[InstitutionUse, ...] = (),
    requirements: tuple[InstitutionRequirementWitness, ...] = (),
    *,
    coverage: tuple[InstitutionLaneCoverage, ...] | None = None,
    high_water: int = 96,
) -> InstitutionNetworkEvidence:
    return InstitutionNetworkEvidence(
        run_id=_RUN,
        config_fingerprint=_CFG,
        finalized_high_water_tick=high_water,
        lane_coverage=_coverage() if coverage is None else coverage,
        uses=uses,
        requirements=requirements,
        losses=(),
        actor_count=3,
        buffered_event_count=len(uses),
        attribution_row_count=0,
        paired_trial_count=0,
    )


def test_five_lanes_and_required_vs_used() -> None:
    uses = []
    requirements = []
    for index, lane in enumerate(InstitutionLane):
        use = _use(
            provider=_ORG_A,
            consumer=_ORG_B,
            lane=lane,
            requirement_key=f"slot:{lane.value}",
            tick=70 + index,
            sources=(_occ(lane.value, "x"),),
        )
        uses.append(use)
        if lane is InstitutionLane.RESOURCES:
            requirements.append(_requirement(use, tick=60))
        if lane is InstitutionLane.ROLES:
            requirements.append(
                _requirement(
                    use,
                    support=InstitutionRequirementSupport.CONTROLLED_WITHHOLDING,
                    tick=61,
                )
            )
    baseline = build_institution_network(
        _evidence(tuple(uses), tuple(requirements)),
        baseline_end=96,
        study_slot_inventory=tuple(f"slot:{lane.value}" for lane in InstitutionLane),
    )
    by_lane = {slot.lane: slot for slot in baseline.slots}
    assert by_lane[InstitutionLane.RESOURCES].qualification is (
        InstitutionSlotQualification.REQUIRED
    )
    assert by_lane[InstitutionLane.ROLES].qualification is (
        InstitutionSlotQualification.CONTROLLED_REQUIRED
    )
    assert by_lane[InstitutionLane.RECORDS].qualification is (
        InstitutionSlotQualification.USED
    )
    assert all(
        edge.support is InstitutionEdgeSupport.LATEST_WINDOW
        for edge in baseline.edges
        if edge.eligible
    )


def test_two_providers_same_slot_are_alternatives() -> None:
    uses = (
        _use(
            provider=_ORG_A,
            consumer=_ORG_C,
            lane=InstitutionLane.RESOURCES,
            requirement_key="slot:shared",
            tick=80,
            sources=(_occ("a"),),
        ),
        _use(
            provider=_ORG_B,
            consumer=_ORG_C,
            lane=InstitutionLane.RESOURCES,
            requirement_key="slot:shared",
            tick=81,
            sources=(_occ("b"),),
        ),
    )
    baseline = build_institution_network(
        _evidence(uses),
        baseline_end=96,
        study_slot_inventory=("slot:shared",),
    )
    slot = baseline.slots[0]
    assert slot.provider_ids == (_ORG_A, _ORG_B)
    assert slot.alternatives is InstitutionProviderEligibility.CLOSED


def test_self_fallback_and_historical_only() -> None:
    uses = (
        _use(
            provider=_ORG_B,
            consumer=_ORG_B,
            lane=InstitutionLane.SKILLS,
            requirement_key="slot:self",
            tick=80,
            sources=(_occ("self"),),
        ),
        _use(
            provider=_ORG_A,
            consumer=_ORG_B,
            lane=InstitutionLane.SKILLS,
            requirement_key="slot:old",
            tick=40,
            sources=(_occ("old"),),
        ),
    )
    baseline = build_institution_network(_evidence(uses), baseline_end=96)
    self_edges = [
        edge
        for edge in baseline.edges
        if edge.support is InstitutionEdgeSupport.SELF_FALLBACK
    ]
    historical = [
        edge
        for edge in baseline.edges
        if edge.support is InstitutionEdgeSupport.HISTORICAL
    ]
    assert len(self_edges) == 1
    assert self_edges[0].eligible
    assert len(historical) == 1
    assert not historical[0].eligible


def test_partial_coverage_reopens_alternatives() -> None:
    use = _use(
        provider=_ORG_A,
        consumer=_ORG_B,
        lane=InstitutionLane.SERVICES,
        requirement_key="slot:svc",
        tick=80,
        sources=(_occ("svc"),),
    )
    baseline = build_institution_network(
        _evidence((use,), coverage=_coverage(InstitutionCoverageStatus.PARTIAL)),
        baseline_end=96,
        study_slot_inventory=("slot:svc",),
    )
    assert baseline.slots[0].alternatives is InstitutionProviderEligibility.OPEN


def test_baseline_end_validation_and_shuffle_stability() -> None:
    uses = (
        _use(
            provider=_ORG_A,
            consumer=_ORG_B,
            lane=InstitutionLane.RECORDS,
            requirement_key="slot:r",
            tick=70,
            sources=(_occ("r1"),),
        ),
        _use(
            provider=_ORG_C,
            consumer=_ORG_B,
            lane=InstitutionLane.RECORDS,
            requirement_key="slot:r2",
            tick=71,
            sources=(_occ("r2"),),
        ),
    )
    left = build_institution_network(_evidence(uses), baseline_end=96)
    right = build_institution_network(_evidence(tuple(reversed(uses))), baseline_end=96)
    assert left.edges == right.edges
    assert left.slots == right.slots
    with pytest.raises(InstitutionNetworkEvidenceError):
        build_institution_network(_evidence(uses), baseline_end=80)
    with pytest.raises(InstitutionNetworkEvidenceError):
        build_institution_network(_evidence(uses, high_water=50), baseline_end=64)


def test_future_evidence_excluded() -> None:
    uses = (
        _use(
            provider=_ORG_A,
            consumer=_ORG_B,
            lane=InstitutionLane.RESOURCES,
            requirement_key="slot:future",
            tick=100,
            sources=(_occ("future"),),
        ),
    )
    baseline = build_institution_network(
        _evidence(uses, high_water=120), baseline_end=96
    )
    assert baseline.edges == ()
    assert baseline.slots == ()


def test_distinct_same_lane_slots_stay_separate() -> None:
    uses = (
        _use(
            provider=_ORG_A,
            consumer=_ORG_B,
            lane=InstitutionLane.RESOURCES,
            requirement_key="slot:alpha",
            tick=80,
            sources=(_occ("alpha"),),
        ),
        _use(
            provider=_ORG_A,
            consumer=_ORG_B,
            lane=InstitutionLane.RESOURCES,
            requirement_key="slot:beta",
            tick=81,
            sources=(_occ("beta"),),
        ),
    )
    baseline = build_institution_network(_evidence(uses), baseline_end=96)
    assert len(baseline.slots) == 2
    assert {slot.requirement_key for slot in baseline.slots} == {
        "slot:alpha",
        "slot:beta",
    }
    assert len(baseline.edges) == 2


def test_requirement_without_matching_use_is_ignored() -> None:
    use = _use(
        provider=_ORG_A,
        consumer=_ORG_B,
        lane=InstitutionLane.RECORDS,
        requirement_key="slot:kept",
        tick=80,
        sources=(_occ("kept"),),
    )
    orphan = InstitutionRequirementWitness(
        witness_key=derive_institution_network_token(
            "requirement",
            InstitutionLane.RECORDS.value,
            _ORG_B,
            "slot:orphan",
            InstitutionRequirementSupport.OBSERVED_MISSING_INPUT.value,
            use.use_key,
            derive_institution_network_token("witness", "denial", "slot:orphan"),
        ),
        consumer_id=_ORG_B,
        lane=InstitutionLane.RECORDS,
        requirement_key="slot:orphan",
        support=InstitutionRequirementSupport.OBSERVED_MISSING_INPUT,
        compatible_use_key=use.use_key,
        denial_or_comparison_token=derive_institution_network_token(
            "witness", "denial", "slot:orphan"
        ),
        source_tick=70,
        run_id=_RUN,
    )
    # Orphan requirement conflicts with use slot identity at seal time.
    with pytest.raises(InstitutionNetworkEvidenceError):
        _evidence((use,), (orphan,))
