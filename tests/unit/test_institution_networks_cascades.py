# mypy: ignore-errors
"""Institution-network cascade and dependence summary tests."""

from __future__ import annotations

import pytest

from analysis.institution_networks import (
    InstitutionCascadeMode,
    InstitutionEdgeSupport,
    InstitutionProviderEligibility,
    InstitutionSlotQualification,
    InstitutionSystemicStatus,
    build_institution_network,
    simulate_institution_cascade,
    summarize_institution_dependence,
)
from analysis.institution_networks_evidence import (
    InstitutionCoverageStatus,
    InstitutionLane,
    InstitutionLaneCoverage,
    InstitutionNetworkEvidence,
    InstitutionNetworkEvidenceError,
    InstitutionRequirementSupport,
    InstitutionRequirementWitness,
    InstitutionSourceCoverageReason,
    InstitutionUse,
    derive_institution_network_token,
    derive_institution_use_key,
)

pytestmark = pytest.mark.unit

_ORG_A = "org-aaaaaaaaaaaaaaaa"
_ORG_B = "org-bbbbbbbbbbbbbbbb"
_ORG_C = "org-cccccccccccccccc"
_ORG_D = "org-dddddddddddddddd"
_ORG_E = "org-eeeeeeeeeeeeeeee"
_RUN = "run-cascade"
_CFG = "cfg-cascade"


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
    tokens = sources or (_occ(provider, consumer, requirement_key, str(tick)),)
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
        actor_count=5,
        buffered_event_count=len(uses),
        attribution_row_count=0,
        paired_trial_count=0,
    )


def _required_edge(
    provider: str,
    consumer: str,
    slot: str,
    *,
    lane: InstitutionLane = InstitutionLane.RESOURCES,
    tick: int = 80,
) -> tuple[InstitutionUse, InstitutionRequirementWitness]:
    use = _use(
        provider=provider,
        consumer=consumer,
        lane=lane,
        requirement_key=slot,
        tick=tick,
        sources=(_occ(provider[-4:], consumer[-4:], slot, str(tick)),),
    )
    return use, _requirement(use, tick=tick - 5)


def test_four_node_ordered_chain() -> None:
    pairs = [
        _required_edge(_ORG_A, _ORG_B, "slot:archive", tick=70),
        _required_edge(
            _ORG_B,
            _ORG_C,
            "slot:teaching",
            lane=InstitutionLane.RECORDS,
            tick=72,
        ),
        _required_edge(
            _ORG_C,
            _ORG_D,
            "slot:skills",
            lane=InstitutionLane.SKILLS,
            tick=74,
        ),
    ]
    uses = tuple(item[0] for item in pairs)
    requirements = tuple(item[1] for item in pairs)
    inventory = ("slot:archive", "slot:teaching", "slot:skills")
    bindings = (
        (_ORG_B, ("slot:archive",), ("slot:teaching",)),
        (_ORG_C, ("slot:teaching",), ("slot:skills",)),
    )
    baseline = build_institution_network(
        _evidence(uses, requirements),
        baseline_end=96,
        study_slot_inventory=inventory,
        bundle_bindings=bindings,
    )
    cascade = simulate_institution_cascade(baseline, seed_ids=(_ORG_A,))
    assert cascade.mode is InstitutionCascadeMode.HYPOTHETICAL
    assert cascade.waves[0].impacted_node_ids == (_ORG_A,)
    assert cascade.max_wave == 3
    assert cascade.waves[1].impacted_node_ids == (_ORG_B,)
    assert cascade.waves[2].impacted_node_ids == (_ORG_C,)
    assert cascade.waves[3].impacted_node_ids == (_ORG_D,)
    assert any(wave.study_workflow_assumption for wave in cascade.waves[1:])


def test_redundant_provider_blocks_propagation() -> None:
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
    requirements = (_requirement(uses[0], tick=70),)
    baseline = build_institution_network(
        _evidence(uses, requirements),
        baseline_end=96,
        study_slot_inventory=("slot:shared",),
    )
    cascade = simulate_institution_cascade(baseline, seed_ids=(_ORG_A,))
    assert cascade.max_wave == 0
    assert cascade.unresolved_exposure_count == 0
    assert all(wave.impacted_node_ids == () for wave in cascade.waves[1:])


def test_simultaneous_seeds_exhaust_alternatives() -> None:
    uses = (
        _use(
            provider=_ORG_A,
            consumer=_ORG_C,
            lane=InstitutionLane.RESOURCES,
            requirement_key="slot:shared",
            tick=80,
            sources=(_occ("a2"),),
        ),
        _use(
            provider=_ORG_B,
            consumer=_ORG_C,
            lane=InstitutionLane.RESOURCES,
            requirement_key="slot:shared",
            tick=81,
            sources=(_occ("b2"),),
        ),
    )
    requirements = (_requirement(uses[0], tick=70),)
    baseline = build_institution_network(
        _evidence(uses, requirements),
        baseline_end=96,
        study_slot_inventory=("slot:shared",),
    )
    cascade = simulate_institution_cascade(
        baseline, seed_ids=(_ORG_B, _ORG_A)
    )
    assert cascade.seed_ids == (_ORG_A, _ORG_B)
    assert cascade.max_wave == 1
    assert cascade.waves[1].impacted_node_ids == (_ORG_C,)


def test_self_fallback_blocks_loss() -> None:
    uses = (
        _use(
            provider=_ORG_A,
            consumer=_ORG_B,
            lane=InstitutionLane.SERVICES,
            requirement_key="slot:svc",
            tick=80,
            sources=(_occ("ext"),),
        ),
        _use(
            provider=_ORG_B,
            consumer=_ORG_B,
            lane=InstitutionLane.SERVICES,
            requirement_key="slot:svc",
            tick=81,
            sources=(_occ("self"),),
        ),
    )
    requirements = (_requirement(uses[0], tick=70),)
    baseline = build_institution_network(
        _evidence(uses, requirements),
        baseline_end=96,
        study_slot_inventory=("slot:svc",),
    )
    assert baseline.slots[0].self_provider
    cascade = simulate_institution_cascade(baseline, seed_ids=(_ORG_A,))
    assert cascade.max_wave == 0


def test_partial_coverage_unresolved_without_propagation() -> None:
    use, requirement = _required_edge(_ORG_A, _ORG_B, "slot:gap", tick=80)
    baseline = build_institution_network(
        _evidence(
            (use,),
            (requirement,),
            coverage=_coverage(InstitutionCoverageStatus.PARTIAL),
        ),
        baseline_end=96,
        study_slot_inventory=("slot:gap",),
    )
    assert baseline.slots[0].alternatives is InstitutionProviderEligibility.OPEN
    cascade = simulate_institution_cascade(baseline, seed_ids=(_ORG_A,))
    assert cascade.unresolved_exposure_count == 1
    assert cascade.waves[1].unresolved_slot_keys
    assert cascade.waves[1].impacted_node_ids == ()
    assert cascade.waves[1].withdrawn_output_keys == ()
    assert all(wave.impacted_node_ids != (_ORG_B,) for wave in cascade.waves)


def test_used_only_does_not_propagate() -> None:
    use = _use(
        provider=_ORG_A,
        consumer=_ORG_B,
        lane=InstitutionLane.RESOURCES,
        requirement_key="slot:used",
        tick=80,
        sources=(_occ("used"),),
    )
    baseline = build_institution_network(
        _evidence((use,)),
        baseline_end=96,
        study_slot_inventory=("slot:used",),
    )
    assert baseline.slots[0].qualification is InstitutionSlotQualification.USED
    cascade = simulate_institution_cascade(baseline, seed_ids=(_ORG_A,))
    assert cascade.max_wave == 0
    assert cascade.unresolved_exposure_count == 0


def test_diamond_and_fanout_summaries() -> None:
    pairs = [
        _required_edge(_ORG_A, _ORG_B, "slot:left", tick=70),
        _required_edge(_ORG_A, _ORG_C, "slot:right", tick=71),
        _required_edge(
            _ORG_B,
            _ORG_D,
            "slot:join",
            lane=InstitutionLane.RECORDS,
            tick=72,
        ),
        _required_edge(
            _ORG_C,
            _ORG_D,
            "slot:join-b",
            lane=InstitutionLane.RECORDS,
            tick=73,
        ),
    ]
    uses = tuple(item[0] for item in pairs)
    requirements = tuple(item[1] for item in pairs)
    inventory = ("slot:left", "slot:right", "slot:join", "slot:join-b")
    bindings = (
        (_ORG_B, ("slot:left",), ("slot:join",)),
        (_ORG_C, ("slot:right",), ("slot:join-b",)),
    )
    baseline = build_institution_network(
        _evidence(uses, requirements),
        baseline_end=96,
        study_slot_inventory=inventory,
        bundle_bindings=bindings,
    )
    summaries = summarize_institution_dependence(baseline)
    by_id = {row.provider_id: row for row in summaries}
    assert by_id[_ORG_A].direct_consumer_count == 2
    assert by_id[_ORG_A].indirect_reachable_count == 1
    assert by_id[_ORG_A].observed_network_exposure == 3
    assert by_id[_ORG_A].systemic_exposure is InstitutionSystemicStatus.TRUE
    assert by_id[_ORG_A].systemic_projected_loss is InstitutionSystemicStatus.TRUE
    cascade = simulate_institution_cascade(baseline, seed_ids=(_ORG_A,))
    assert cascade.max_wave >= 2


def test_cycle_without_challenged_member_stops() -> None:
    uses = (
        _use(
            provider=_ORG_A,
            consumer=_ORG_B,
            lane=InstitutionLane.ROLES,
            requirement_key="slot:ab",
            tick=70,
            sources=(_occ("ab"),),
        ),
        _use(
            provider=_ORG_B,
            consumer=_ORG_A,
            lane=InstitutionLane.ROLES,
            requirement_key="slot:ba",
            tick=71,
            sources=(_occ("ba"),),
        ),
    )
    requirements = (
        _requirement(uses[0], tick=60),
        _requirement(uses[1], tick=61),
    )
    baseline = build_institution_network(
        _evidence(uses, requirements),
        baseline_end=96,
        study_slot_inventory=("slot:ab", "slot:ba"),
        bundle_bindings=(
            (_ORG_B, ("slot:ab",), ("slot:ba",)),
            (_ORG_A, ("slot:ba",), ("slot:ab",)),
        ),
    )
    cascade = simulate_institution_cascade(baseline, seed_ids=(_ORG_A,))
    assert cascade.waves[1].impacted_node_ids == (_ORG_B,)
    # Cycle may withdraw A's gated output later without a second node impact.
    assert all(wave.impacted_node_ids != (_ORG_A,) for wave in cascade.waves[1:])
    assert sum(len(wave.impacted_node_ids) for wave in cascade.waves[1:]) == 1


def test_unknown_inventory_marks_projected_loss_unknown() -> None:
    use, requirement = _required_edge(_ORG_A, _ORG_B, "slot:unknown", tick=80)
    baseline = build_institution_network(
        _evidence((use,), (requirement,)),
        baseline_end=96,
        study_slot_inventory=(),
    )
    assert baseline.slots[0].alternatives is InstitutionProviderEligibility.UNKNOWN
    summaries = summarize_institution_dependence(baseline)
    assert summaries[0].systemic_projected_loss is InstitutionSystemicStatus.UNKNOWN
    assert summaries[0].systemic_exposure is InstitutionSystemicStatus.FALSE


def test_observed_mode_label_and_seed_validation() -> None:
    use, requirement = _required_edge(_ORG_A, _ORG_B, "slot:mode", tick=80)
    baseline = build_institution_network(
        _evidence((use,), (requirement,)),
        baseline_end=96,
        study_slot_inventory=("slot:mode",),
    )
    observed = simulate_institution_cascade(
        baseline,
        seed_ids=(_ORG_A,),
        mode=InstitutionCascadeMode.OBSERVED,
    )
    assert observed.mode is InstitutionCascadeMode.OBSERVED
    with pytest.raises(InstitutionNetworkEvidenceError):
        simulate_institution_cascade(baseline, seed_ids=())
    with pytest.raises(InstitutionNetworkEvidenceError):
        simulate_institution_cascade(baseline, seed_ids=(_ORG_A, _ORG_A))
    with pytest.raises(InstitutionNetworkEvidenceError):
        simulate_institution_cascade(baseline, seed_ids=(_ORG_E,))


def test_historical_edges_excluded_from_exposure() -> None:
    uses = (
        _use(
            provider=_ORG_A,
            consumer=_ORG_B,
            lane=InstitutionLane.RESOURCES,
            requirement_key="slot:old",
            tick=40,
            sources=(_occ("old"),),
        ),
        _use(
            provider=_ORG_C,
            consumer=_ORG_D,
            lane=InstitutionLane.RESOURCES,
            requirement_key="slot:new",
            tick=80,
            sources=(_occ("new"),),
        ),
    )
    baseline = build_institution_network(_evidence(uses), baseline_end=96)
    historical = [
        edge
        for edge in baseline.edges
        if edge.support is InstitutionEdgeSupport.HISTORICAL
    ]
    assert historical
    summaries = summarize_institution_dependence(baseline)
    assert all(row.provider_id != _ORG_A for row in summaries)
    assert {row.provider_id for row in summaries} == {_ORG_C}


def test_shuffle_stable_cascade() -> None:
    pairs = [
        _required_edge(_ORG_A, _ORG_B, "slot:s1", tick=70),
        _required_edge(_ORG_B, _ORG_C, "slot:s2", lane=InstitutionLane.SKILLS, tick=72),
    ]
    uses = tuple(item[0] for item in pairs)
    requirements = tuple(item[1] for item in pairs)
    inventory = ("slot:s1", "slot:s2")
    bindings = ((_ORG_B, ("slot:s1",), ("slot:s2",)),)
    left = build_institution_network(
        _evidence(uses, requirements),
        baseline_end=96,
        study_slot_inventory=inventory,
        bundle_bindings=bindings,
    )
    right = build_institution_network(
        _evidence(tuple(reversed(uses)), tuple(reversed(requirements))),
        baseline_end=96,
        study_slot_inventory=tuple(reversed(inventory)),
        bundle_bindings=bindings,
    )
    assert simulate_institution_cascade(left, seed_ids=(_ORG_A,)) == (
        simulate_institution_cascade(right, seed_ids=(_ORG_A,))
    )
    assert summarize_institution_dependence(left) == summarize_institution_dependence(
        right
    )


def test_disjoint_and_bundle_requires_all_slots() -> None:
    use_x = _use(
        provider=_ORG_A,
        consumer=_ORG_C,
        lane=InstitutionLane.RESOURCES,
        requirement_key="slot:x",
        tick=70,
        sources=(_occ("x"),),
    )
    use_y = _use(
        provider=_ORG_B,
        consumer=_ORG_C,
        lane=InstitutionLane.RESOURCES,
        requirement_key="slot:y",
        tick=71,
        sources=(_occ("y"),),
    )
    use_out = _use(
        provider=_ORG_C,
        consumer=_ORG_D,
        lane=InstitutionLane.SERVICES,
        requirement_key="slot:out",
        tick=72,
        sources=(_occ("out"),),
    )
    requirements = (
        _requirement(use_x, tick=60),
        _requirement(use_y, tick=61),
        _requirement(use_out, tick=62),
    )
    baseline = build_institution_network(
        _evidence((use_x, use_y, use_out), requirements),
        baseline_end=96,
        study_slot_inventory=("slot:x", "slot:y", "slot:out"),
        bundle_bindings=((_ORG_C, ("slot:x", "slot:y"), ("slot:out",)),),
    )
    # Exhausting only slot:x impacts C but does not withdraw slot:out (AND).
    single = simulate_institution_cascade(baseline, seed_ids=(_ORG_A,))
    assert single.max_wave == 1
    assert single.waves[1].impacted_node_ids == (_ORG_C,)
    assert single.waves[1].withdrawn_output_keys == ()
    assert all(wave.impacted_node_ids != (_ORG_D,) for wave in single.waves)

    both = simulate_institution_cascade(baseline, seed_ids=(_ORG_A, _ORG_B))
    assert both.max_wave == 2
    assert both.waves[1].impacted_node_ids == (_ORG_C,)
    assert "org-cccccccccccccccc:slot:out" in both.waves[1].withdrawn_output_keys
    assert both.waves[2].impacted_node_ids == (_ORG_D,)
