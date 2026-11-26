# mypy: ignore-errors
"""Archive → teaching → production → maintenance chain and controls."""

from __future__ import annotations

import pytest

from analysis.institution_networks import (
    InstitutionProviderEligibility,
    InstitutionSlotQualification,
    build_institution_network,
    simulate_institution_cascade,
)
from analysis.institution_networks_evidence import InstitutionLane
from analysis.institution_networks_report import (
    build_institution_network_report,
    encode_institution_network_report,
)
from tests.unit.institution_networks_fixture import (
    ORG_ARCHIVE,
    ORG_BACKUP,
    ORG_MAINTENANCE,
    ORG_PRODUCTION,
    ORG_TEACHING,
    SLOT_ARCHIVE,
    SLOT_MAINTENANCE,
    chain_evidence,
    chain_study,
    five_lane_used_evidence,
)

pytestmark = pytest.mark.unit


def test_four_node_chain_three_conditional_waves() -> None:
    evidence = chain_evidence()
    study = chain_study()
    bindings = tuple(
        (bundle.node_id, bundle.indispensable_slot_keys, bundle.outgoing_slot_keys)
        for bundle in study.bundles
    )
    baseline = build_institution_network(
        evidence,
        baseline_end=96,
        study_slot_inventory=study.slot_inventory,
        bundle_bindings=bindings,
    )
    cascade = simulate_institution_cascade(baseline, seed_ids=(ORG_ARCHIVE,))
    assert cascade.max_wave == 3
    assert cascade.waves[1].impacted_node_ids == (ORG_TEACHING,)
    assert cascade.waves[2].impacted_node_ids == (ORG_PRODUCTION,)
    assert cascade.waves[3].impacted_node_ids == (ORG_MAINTENANCE,)
    assert any(wave.study_workflow_assumption for wave in cascade.waves[1:])


def test_backup_provider_blocks_first_wave() -> None:
    evidence = chain_evidence(with_backup=True)
    study = chain_study(with_backup=True)
    bindings = tuple(
        (bundle.node_id, bundle.indispensable_slot_keys, bundle.outgoing_slot_keys)
        for bundle in study.bundles
    )
    baseline = build_institution_network(
        evidence,
        baseline_end=96,
        study_slot_inventory=study.slot_inventory,
        bundle_bindings=bindings,
    )
    archive_slot = next(
        slot
        for slot in baseline.slots
        if slot.requirement_key == SLOT_ARCHIVE
    )
    assert ORG_BACKUP in archive_slot.provider_ids
    cascade = simulate_institution_cascade(baseline, seed_ids=(ORG_ARCHIVE,))
    assert cascade.max_wave == 0
    assert all(wave.impacted_node_ids == () for wave in cascade.waves[1:])


def test_open_inventory_unresolved_without_propagation() -> None:
    evidence = chain_evidence()
    baseline = build_institution_network(
        evidence,
        baseline_end=96,
        study_slot_inventory=(),
    )
    assert all(
        slot.alternatives is InstitutionProviderEligibility.UNKNOWN
        for slot in baseline.slots
        if slot.qualification is not InstitutionSlotQualification.USED
        or slot.provider_ids
    )
    required = [
        slot
        for slot in baseline.slots
        if slot.qualification
        in {
            InstitutionSlotQualification.REQUIRED,
            InstitutionSlotQualification.CONTROLLED_REQUIRED,
        }
    ]
    assert required
    cascade = simulate_institution_cascade(baseline, seed_ids=(ORG_ARCHIVE,))
    assert cascade.unresolved_exposure_count >= 1
    assert all(wave.impacted_node_ids != (ORG_TEACHING,) for wave in cascade.waves)


def test_five_lanes_used_without_necessity() -> None:
    evidence = five_lane_used_evidence()
    baseline = build_institution_network(
        evidence,
        baseline_end=96,
        study_slot_inventory=tuple(f"slot:{lane.value}" for lane in InstitutionLane),
    )
    assert {slot.lane for slot in baseline.slots} == set(InstitutionLane)
    assert all(
        slot.qualification is InstitutionSlotQualification.USED
        for slot in baseline.slots
    )
    cascade = simulate_institution_cascade(baseline, seed_ids=(ORG_ARCHIVE,))
    assert cascade.max_wave == 0
    assert cascade.unresolved_exposure_count == 0


def test_report_bytes_stable_across_builds() -> None:
    evidence = chain_evidence()
    study = chain_study()
    bindings = tuple(
        (bundle.node_id, bundle.indispensable_slot_keys, bundle.outgoing_slot_keys)
        for bundle in study.bundles
    )
    left = build_institution_network_report(
        evidence,
        committed_through=96,
        captured_through=96,
        capture_status="captured",
        seed_ids=(ORG_ARCHIVE,),
        study_slot_inventory=study.slot_inventory,
        bundle_bindings=bindings,
    )
    right = build_institution_network_report(
        evidence,
        committed_through=96,
        captured_through=96,
        capture_status="captured",
        seed_ids=(ORG_ARCHIVE,),
        study_slot_inventory=study.slot_inventory,
        bundle_bindings=bindings,
    )
    assert encode_institution_network_report(left) == encode_institution_network_report(
        right
    )
    assert left.scenarios[0].cascade["max_wave"] == 3


def test_near_miss_self_only_maintenance_is_not_inter_node() -> None:
    evidence = chain_evidence()
    study = chain_study()
    baseline = build_institution_network(
        evidence,
        baseline_end=96,
        study_slot_inventory=study.slot_inventory,
    )
    maint = [
        edge
        for edge in baseline.edges
        if edge.requirement_key == SLOT_MAINTENANCE
    ]
    assert maint
    assert all(edge.provider_id == edge.consumer_id for edge in maint)
