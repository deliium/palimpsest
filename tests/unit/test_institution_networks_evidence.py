# mypy: ignore-errors
"""Institution-network evidence contract tests."""

from __future__ import annotations

import pytest

from analysis.institution_networks_evidence import (
    MAX_INSTITUTION_NETWORK_ACTORS,
    MAX_INSTITUTION_NETWORK_HORIZON,
    MAX_INSTITUTION_NETWORK_USES,
    MAX_INSTITUTION_NETWORK_WITNESSES,
    InstitutionCoverageStatus,
    InstitutionLane,
    InstitutionLaneCoverage,
    InstitutionLoss,
    InstitutionLossBasis,
    InstitutionNetworkEvidence,
    InstitutionNetworkEvidenceError,
    InstitutionRequirementSupport,
    InstitutionRequirementWitness,
    InstitutionSourceCoverageReason,
    InstitutionUse,
    derive_institution_network_token,
    derive_institution_use_key,
    validate_institution_network_evidence,
)
from analysis.organizations import (
    OrganizationConceptRow,
    OrganizationGoalRow,
    OrganizationHarvestRows,
    OrganizationMemberRow,
    OrganizationOwnerRow,
    OrganizationProcedureRow,
    OrganizationRecordRow,
    OrganizationResourceRow,
    OrganizationRoleRow,
)
from experiments.institution_networks_evidence import (
    InstitutionKnowledgeProvenanceRow,
    InstitutionMandateRow,
    InstitutionNetworkOwnerSnapshot,
    InstitutionNetworkProjectionRequest,
    InstitutionNetworkTickBatch,
    InstitutionPairedTrial,
    InstitutionStudySpec,
    project_institution_network_evidence,
)
from world.effects import ActionCause
from world.events import (
    DeathCause,
    Died,
    Given,
    ItemCrafted,
    LifeStatus,
    OccurrenceContext,
    ProjectContributed,
    ProjectShortage,
    PublicGoodBenefit,
    RepositoryMemberDeposited,
    RepositoryMemberRetrieved,
    WorldEvent,
    target_id_for_details,
)
from world.identifiers import (
    EntityId,
    EventId,
    RecipeId,
    RequestId,
    WorldId,
    WorldRevision,
)

pytestmark = pytest.mark.unit

_ORG_A = "org-aaaaaaaaaaaaaaaa"
_ORG_B = "org-bbbbbbbbbbbbbbbb"
_ORG_C = "org-cccccccccccccccc"
_RUN = "run-inet-1"
_CFG = "cfg-inet-1"


def _occ(*parts: str) -> str:
    return derive_institution_network_token("occurrence", *parts)


def _coverage(
    *,
    status: InstitutionCoverageStatus = InstitutionCoverageStatus.COMPLETE,
    reasons: tuple[InstitutionSourceCoverageReason, ...] = (),
    start: int | None = 0,
    end: int | None = 32,
) -> tuple[InstitutionLaneCoverage, ...]:
    rows: list[InstitutionLaneCoverage] = []
    for lane in InstitutionLane:
        if status is InstitutionCoverageStatus.UNAVAILABLE:
            rows.append(
                InstitutionLaneCoverage(
                    lane=lane,
                    status=status,
                    reasons=reasons or (InstitutionSourceCoverageReason.CHANNEL_OFF,),
                    interval_start=None,
                    interval_end=None,
                )
            )
        elif status is InstitutionCoverageStatus.PARTIAL:
            rows.append(
                InstitutionLaneCoverage(
                    lane=lane,
                    status=status,
                    reasons=reasons
                    or (InstitutionSourceCoverageReason.MISSING_SOURCE,),
                    interval_start=start,
                    interval_end=end,
                )
            )
        else:
            rows.append(
                InstitutionLaneCoverage(
                    lane=lane,
                    status=InstitutionCoverageStatus.COMPLETE,
                    reasons=(),
                    interval_start=start if start is not None else 0,
                    interval_end=end if end is not None else 32,
                )
            )
    return tuple(rows)


def _use(
    *,
    provider: str = _ORG_A,
    consumer: str = _ORG_B,
    lane: InstitutionLane = InstitutionLane.RESOURCES,
    requirement_key: str = "material:plank",
    sources: tuple[str, ...] | None = None,
    tick: int = 10,
    run_id: str = _RUN,
) -> InstitutionUse:
    tokens = sources if sources is not None else (_occ("given-1"), _occ("use-1"))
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
        run_id=run_id,
    )


def _requirement(
    use: InstitutionUse,
    *,
    support: InstitutionRequirementSupport = (
        InstitutionRequirementSupport.OBSERVED_MISSING_INPUT
    ),
    denial: str | None = None,
    tick: int | None = None,
    run_id: str | None = None,
) -> InstitutionRequirementWitness:
    denial_token = denial or derive_institution_network_token(
        "witness", "denial", use.requirement_key
    )
    witness_key = derive_institution_network_token(
        "requirement",
        use.lane.value,
        use.consumer_id,
        use.requirement_key,
        support.value,
        use.use_key,
        denial_token,
    )
    return InstitutionRequirementWitness(
        witness_key=witness_key,
        consumer_id=use.consumer_id,
        lane=use.lane,
        requirement_key=use.requirement_key,
        support=support,
        compatible_use_key=use.use_key,
        denial_or_comparison_token=denial_token,
        source_tick=use.last_source_tick if tick is None else tick,
        run_id=use.run_id if run_id is None else run_id,
    )


def _loss(
    *,
    node: str = _ORG_A,
    tick: int = 20,
    basis: InstitutionLossBasis = InstitutionLossBasis.LAST_EXECUTOR_DEATH,
    sources: tuple[str, ...] | None = None,
    run_id: str = _RUN,
) -> InstitutionLoss:
    tokens = sources if sources is not None else (_occ("died-1"),)
    key = derive_institution_network_token(
        "loss", node, str(tick), basis.value, *tokens
    )
    return InstitutionLoss(
        loss_key=key,
        node_id=node,
        tick=tick,
        basis=basis,
        source_tokens=tokens,
        run_id=run_id,
    )


def _evidence(
    *,
    uses: tuple[InstitutionUse, ...] = (),
    requirements: tuple[InstitutionRequirementWitness, ...] = (),
    losses: tuple[InstitutionLoss, ...] = (),
    coverage: tuple[InstitutionLaneCoverage, ...] | None = None,
    high_water: int = 32,
    actor_count: int = 2,
    buffered_event_count: int = 0,
    attribution_row_count: int = 0,
    paired_trial_count: int = 0,
    seal_reason: str | None = None,
) -> InstitutionNetworkEvidence:
    return InstitutionNetworkEvidence(
        run_id=_RUN,
        config_fingerprint=_CFG,
        finalized_high_water_tick=high_water,
        lane_coverage=_coverage(end=high_water) if coverage is None else coverage,
        uses=uses,
        requirements=requirements,
        losses=losses,
        actor_count=actor_count,
        buffered_event_count=buffered_event_count,
        attribution_row_count=attribution_row_count,
        paired_trial_count=paired_trial_count,
        seal_reason=seal_reason,
    )


def test_all_lanes_and_support_classes_are_representable() -> None:
    uses = tuple(
        _use(
            lane=lane,
            requirement_key=f"slot:{lane.value}",
            sources=(_occ(lane.value, "a"), _occ(lane.value, "b")),
            tick=4 + index,
        )
        for index, lane in enumerate(InstitutionLane)
    )
    requirements = (
        _requirement(uses[0]),
        _requirement(
            uses[1],
            support=InstitutionRequirementSupport.CONTROLLED_WITHHOLDING,
            denial=derive_institution_network_token("paired_trial", "arm-a"),
        ),
    )
    losses = (
        _loss(basis=InstitutionLossBasis.LAST_EXECUTOR_DEATH),
        _loss(
            node=_ORG_B,
            tick=21,
            basis=InstitutionLossBasis.ORGANIZATION_WIDE_EXECUTOR_LOSS,
            sources=(_occ("died-2"), _occ("died-3")),
        ),
        _loss(
            node=_ORG_C,
            tick=22,
            basis=InstitutionLossBasis.SCOPED_FUNCTION_INTERRUPTION,
            sources=(_occ("scoped-1"),),
        ),
    )
    evidence = _evidence(uses=uses, requirements=requirements, losses=losses)
    validate_institution_network_evidence(evidence)
    assert {row.lane for row in evidence.uses} == set(InstitutionLane)
    assert {row.support for row in evidence.requirements} == set(
        InstitutionRequirementSupport
    )
    assert {row.basis for row in evidence.losses} == set(InstitutionLossBasis)


def test_complete_empty_is_captured_zero_not_unknown() -> None:
    evidence = _evidence()
    assert evidence.uses == ()
    assert all(
        row.status is InstitutionCoverageStatus.COMPLETE
        for row in evidence.lane_coverage
    )


def test_bool_tick_rejected() -> None:
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        InstitutionUse(
            use_key=derive_institution_network_token("use", "x"),
            provider_id=_ORG_A,
            consumer_id=_ORG_B,
            lane=InstitutionLane.RESOURCES,
            requirement_key="material:plank",
            source_tokens=(_occ("a"),),
            last_source_tick=True,  # type: ignore[arg-type]
            run_id=_RUN,
        )
    assert exc.value.reason_code == "institution_networks_invalid_integer"


def test_wrong_run_and_future_reference_rejected() -> None:
    use = _use(tick=10)
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        _evidence(uses=(use,), high_water=5)
    assert exc.value.reason_code == "institution_networks_clock_mismatch"

    foreign = _use(run_id="run-other")
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        _evidence(uses=(foreign,))
    assert exc.value.reason_code == "institution_networks_run_mismatch"


def test_conflicting_use_key_rejected() -> None:
    tokens = (_occ("a"), _occ("b"))
    key = derive_institution_use_key(
        lane=InstitutionLane.RESOURCES,
        provider_id=_ORG_A,
        consumer_id=_ORG_B,
        requirement_key="material:plank",
        source_occurrence_ids=tokens,
    )
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        InstitutionUse(
            use_key=derive_institution_network_token("use", "tampered"),
            provider_id=_ORG_A,
            consumer_id=_ORG_B,
            lane=InstitutionLane.RESOURCES,
            requirement_key="material:plank",
            source_tokens=tokens,
            last_source_tick=10,
            run_id=_RUN,
        )
    assert exc.value.reason_code == "institution_networks_conflict"
    assert key.startswith("inet-")


def test_identical_projection_retry_deduplicates_via_key() -> None:
    first = _use()
    second = _use()
    assert first == second
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        _evidence(uses=(first, second))
    assert exc.value.reason_code == "institution_networks_duplicate_key"


def test_requirement_must_match_compatible_use() -> None:
    use = _use()
    other = _use(
        lane=InstitutionLane.RECORDS,
        requirement_key="record:alpha",
        sources=(_occ("dep"), _occ("ret")),
    )
    denial = derive_institution_network_token("witness", "denial", "x")
    witness_key = derive_institution_network_token(
        "requirement",
        use.lane.value,
        use.consumer_id,
        use.requirement_key,
        InstitutionRequirementSupport.OBSERVED_MISSING_INPUT.value,
        other.use_key,
        denial,
    )
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        _evidence(
            uses=(use, other),
            requirements=(
                InstitutionRequirementWitness(
                    witness_key=witness_key,
                    consumer_id=use.consumer_id,
                    lane=use.lane,
                    requirement_key=use.requirement_key,
                    support=InstitutionRequirementSupport.OBSERVED_MISSING_INPUT,
                    compatible_use_key=other.use_key,
                    denial_or_comparison_token=denial,
                    source_tick=10,
                    run_id=_RUN,
                ),
            ),
        )
    assert exc.value.reason_code == "institution_networks_conflict"


def test_unavailable_and_partial_coverage_rules() -> None:
    unavailable = _coverage(
        status=InstitutionCoverageStatus.UNAVAILABLE,
        reasons=(InstitutionSourceCoverageReason.CHANNEL_OFF,),
    )
    evidence = _evidence(coverage=unavailable)
    assert all(
        row.status is InstitutionCoverageStatus.UNAVAILABLE
        for row in evidence.lane_coverage
    )

    with pytest.raises(InstitutionNetworkEvidenceError):
        InstitutionLaneCoverage(
            lane=InstitutionLane.RESOURCES,
            status=InstitutionCoverageStatus.COMPLETE,
            reasons=(InstitutionSourceCoverageReason.BUDGET,),
            interval_start=0,
            interval_end=8,
        )

    with pytest.raises(InstitutionNetworkEvidenceError):
        InstitutionLaneCoverage(
            lane=InstitutionLane.RESOURCES,
            status=InstitutionCoverageStatus.PARTIAL,
            reasons=(),
            interval_start=0,
            interval_end=8,
        )


def test_actor_cap_at_n_and_n_plus_one() -> None:
    _evidence(actor_count=MAX_INSTITUTION_NETWORK_ACTORS)
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        _evidence(actor_count=MAX_INSTITUTION_NETWORK_ACTORS + 1)
    assert exc.value.reason_code == "institution_networks_cap_overflow"


def test_horizon_and_use_caps() -> None:
    _evidence(high_water=MAX_INSTITUTION_NETWORK_HORIZON)
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        _evidence(high_water=MAX_INSTITUTION_NETWORK_HORIZON + 1)
    assert exc.value.reason_code == "institution_networks_cap_overflow"

    many = tuple(
        _use(
            requirement_key=f"slot:{index}",
            sources=(_occ("u", str(index)),),
            tick=1,
        )
        for index in range(MAX_INSTITUTION_NETWORK_USES + 1)
    )
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        _evidence(uses=many)
    assert exc.value.reason_code == "institution_networks_cap_overflow"


def test_combined_witness_cap() -> None:
    # Stay under the use cap while exceeding the combined witness budget.
    use_budget = MAX_INSTITUTION_NETWORK_USES
    remainder = MAX_INSTITUTION_NETWORK_WITNESSES - use_budget + 1
    uses = tuple(
        _use(
            requirement_key=f"slot:{index}",
            sources=(_occ("cap", str(index)),),
            tick=1,
        )
        for index in range(use_budget)
    )
    losses = tuple(
        _loss(
            node=_ORG_A if index % 2 == 0 else _ORG_B,
            tick=2 + index,
            sources=(_occ("loss", str(index)),),
        )
        for index in range(remainder)
    )
    with pytest.raises(InstitutionNetworkEvidenceError) as exc:
        _evidence(uses=uses, losses=losses, high_water=2 + remainder)
    assert exc.value.reason_code == "institution_networks_cap_overflow"


def test_source_token_order_is_canonical() -> None:
    left = (_occ("z"), _occ("a"))
    right = (_occ("a"), _occ("z"))
    first = _use(sources=left)
    second = _use(sources=right)
    assert first.use_key == second.use_key
    assert first.source_tokens == tuple(sorted(left))
    assert second.source_tokens == first.source_tokens


def test_lane_coverage_sorted_and_complete_set_required() -> None:
    rows = list(_coverage())
    shuffled = tuple(reversed(rows))
    evidence = _evidence(coverage=shuffled)
    assert [row.lane for row in evidence.lane_coverage] == sorted(
        InstitutionLane, key=lambda lane: lane.value
    )

    with pytest.raises(InstitutionNetworkEvidenceError):
        _evidence(coverage=(rows[0],))


def test_all_coverage_reason_codes_accepted() -> None:
    for reason in InstitutionSourceCoverageReason:
        coverage = _coverage(
            status=InstitutionCoverageStatus.PARTIAL,
            reasons=(reason,),
            start=0,
            end=16,
        )
        evidence = _evidence(coverage=coverage, high_water=16)
        assert evidence.lane_coverage[0].reasons == (reason,)


# ---------------------------------------------------------------------------
# Task 2: projection adapters
# ---------------------------------------------------------------------------

_WORLD = WorldId("world-inet")
_PROJ_RUN = "run-inet-proj"


def _owner_row(owner_id: str, concept_count: int = 1) -> OrganizationOwnerRow:
    return OrganizationOwnerRow(
        owner_id=owner_id,
        concept_count=concept_count,
        lineage_count=0,
        notices=(),
        policy_version="organization-concepts.v1",
    )


def _concept(
    owner: str,
    concept_id: str,
    *,
    first: int = 0,
    last: int = 63,
) -> OrganizationConceptRow:
    return OrganizationConceptRow(
        owner_id=owner,
        organization_id=concept_id,
        creation_tick=first,
        status="active",
        temporal_scope="ongoing",
        strength=1.0,
        member_evidence_count=1,
        structural_channel_count=1,
        first_tick=first,
        last_tick=last,
        predecessor_ids=(),
        structural_signature=f"sig:{concept_id}",
    )


def _member(
    owner: str, concept_id: str, member_id: str, *, first: int = 0, last: int = 63
) -> OrganizationMemberRow:
    return OrganizationMemberRow(
        owner_id=owner,
        organization_id=concept_id,
        member_id=member_id,
        status="explicit",
        basis="observation",
        temporal_scope="ongoing",
        first_tick=first,
        last_tick=last,
        expires_tick=None,
        strength=1.0,
        channels=("interaction",),
        independently_evidenced=True,
    )


def _harvest_pair() -> tuple[OrganizationHarvestRows, OrganizationHarvestRows]:
    archive = OrganizationHarvestRows(
        owner=_owner_row("ada"),
        concepts=(_concept("ada", "orgc-archive"),),
        members=(_member("ada", "orgc-archive", "body-ada"),),
        records=(
            OrganizationRecordRow(
                owner_id="ada",
                organization_id="orgc-archive",
                record_kind="record",
                anchor_id="artifact-1",
                integrity=1.0,
                custody_belief="held",
                first_tick=0,
                last_tick=63,
            ),
        ),
        resources=(
            OrganizationResourceRow(
                owner_id="ada",
                organization_id="orgc-archive",
                resource_kind="item",
                anchor_id="item-plank",
                access_belief="controlled",
                first_tick=0,
                last_tick=63,
            ),
        ),
        roles=(
            OrganizationRoleRow(
                owner_id="ada",
                organization_id="orgc-archive",
                office_id="project-maintain",
                function="maintain",
                context_key="project-maintain",
                occupant_ids=("body-ada",),
                status="active",
                first_tick=0,
                last_tick=63,
            ),
        ),
        goals=(
            OrganizationGoalRow(
                owner_id="ada",
                organization_id="orgc-archive",
                anchor_kind="collective_project",
                anchor_id="project-archive",
                status="active",
                first_tick=0,
                last_tick=63,
            ),
        ),
    )
    teaching = OrganizationHarvestRows(
        owner=_owner_row("ben"),
        concepts=(_concept("ben", "orgc-teach"),),
        members=(_member("ben", "orgc-teach", "body-ben"),),
        goals=(
            OrganizationGoalRow(
                owner_id="ben",
                organization_id="orgc-teach",
                anchor_kind="collective_project",
                anchor_id="project-teach",
                status="active",
                first_tick=0,
                last_tick=63,
            ),
        ),
        procedures=(
            OrganizationProcedureRow(
                owner_id="ben",
                organization_id="orgc-teach",
                procedure_kind="craft",
                anchor_id="craft_tool",
                recurrence=1,
                status="active",
                first_tick=0,
                last_tick=63,
            ),
        ),
    )
    return archive, teaching


def _evt(
    details: object,
    *,
    tick: int,
    sequence: int = 0,
    actor: str,
    schema: int,
) -> WorldEvent:
    request = RequestId(f"req-{tick}-{sequence}")
    return WorldEvent(
        event_id=EventId(f"evt-{tick}-{sequence}"),
        run_id=_PROJ_RUN,
        world_id=_WORLD,
        tick=tick,
        sequence=sequence,
        request_id=request,
        resulting_revision=WorldRevision(tick + 1),
        schema_version=schema,
        details=details,
        actor_id=EntityId(actor),
        target_id=target_id_for_details(details),
        cause=ActionCause(request, EntityId(actor)),
        occurrence=OccurrenceContext(origin_location_id=EntityId("loc-1")),
    )


def _snapshot(
    harvest: tuple[OrganizationHarvestRows, ...],
    *,
    tick: int,
    mandates: tuple[InstitutionMandateRow, ...] = (),
    knowledge: tuple[InstitutionKnowledgeProvenanceRow, ...] = (),
    living: tuple[str, ...] = ("body-ada", "body-ben"),
) -> InstitutionNetworkOwnerSnapshot:
    return InstitutionNetworkOwnerSnapshot(
        standing_before_tick=tick,
        harvest_rows=harvest,
        mandates=mandates,
        knowledge=knowledge,
        living_entity_ids=living,
    )


def _project(
    batches: tuple[InstitutionNetworkTickBatch, ...],
    *,
    study: InstitutionStudySpec | None = None,
    mandates: tuple[InstitutionMandateRow, ...] = (),
    knowledge: tuple[InstitutionKnowledgeProvenanceRow, ...] = (),
) -> object:
    harvest = _harvest_pair()
    high = max((batch.tick for batch in batches), default=0)
    snapshots = tuple(
        _snapshot(
            harvest,
            tick=tick,
            mandates=mandates,
            knowledge=knowledge,
        )
        for tick in range(high + 1)
    )
    return project_institution_network_evidence(
        InstitutionNetworkProjectionRequest(
            run_id=_PROJ_RUN,
            config_fingerprint="cfg-proj",
            batches=batches,
            snapshots=snapshots,
            entity_to_agent={"body-ada": "ada", "body-ben": "ben"},
            study=study,
        )
    )


def test_records_lane_positive_and_same_actor_near_miss() -> None:
    deposit = _evt(
        RepositoryMemberDeposited(
            repository_id=EntityId("repo-1"),
            artifact_id=EntityId("artifact-1"),
            member_count=1,
            actor_id=EntityId("body-ada"),
            success=True,
        ),
        tick=4,
        actor="body-ada",
        schema=14,
    )
    retrieve = _evt(
        RepositoryMemberRetrieved(
            repository_id=EntityId("repo-1"),
            artifact_id=EntityId("artifact-1"),
            member_count=1,
            actor_id=EntityId("body-ben"),
            hold=True,
            success=True,
        ),
        tick=8,
        actor="body-ben",
        schema=14,
    )
    evidence = _project(
        (
            InstitutionNetworkTickBatch(
                tick=4, resulting_revision=5, events=(deposit,)
            ),
            InstitutionNetworkTickBatch(
                tick=8, resulting_revision=9, events=(retrieve,)
            ),
        )
    )
    records = [use for use in evidence.uses if use.lane is InstitutionLane.RECORDS]
    assert len(records) == 1
    assert records[0].provider_id != records[0].consumer_id

    same_actor = _evt(
        RepositoryMemberRetrieved(
            repository_id=EntityId("repo-1"),
            artifact_id=EntityId("artifact-1"),
            member_count=1,
            actor_id=EntityId("body-ada"),
            hold=True,
            success=True,
        ),
        tick=8,
        actor="body-ada",
        schema=14,
    )
    miss = _project(
        (
            InstitutionNetworkTickBatch(
                tick=4, resulting_revision=5, events=(deposit,)
            ),
            InstitutionNetworkTickBatch(
                tick=8, resulting_revision=9, events=(same_actor,)
            ),
        )
    )
    assert [use for use in miss.uses if use.lane is InstitutionLane.RECORDS] == []


def test_resources_lane_transfer_then_contribution() -> None:
    given = _evt(
        Given(
            recipient_id=EntityId("body-ben"),
            item_id=EntityId("item-plank"),
            resulting_holder_id=EntityId("body-ben"),
        ),
        tick=3,
        actor="body-ada",
        schema=6,
    )
    contrib = _evt(
        ProjectContributed(
            project_id=EntityId("project-teach"),
            actor_id=EntityId("body-ben"),
            accepted=True,
            labor_done=0,
            materials_done=1,
            item_id=EntityId("item-plank"),
        ),
        tick=6,
        actor="body-ben",
        schema=19,
    )
    evidence = _project(
        (
            InstitutionNetworkTickBatch(tick=3, resulting_revision=4, events=(given,)),
            InstitutionNetworkTickBatch(
                tick=6, resulting_revision=7, events=(contrib,)
            ),
        ),
        study=InstitutionStudySpec(
            material_requirements={"project-teach": "resources:project-teach:plank"}
        ),
    )
    resource_uses = [
        use for use in evidence.uses if use.lane is InstitutionLane.RESOURCES
    ]
    assert len(resource_uses) == 1
    assert resource_uses[0].requirement_key == "resources:project-teach:plank"


def test_resources_broken_custody_near_miss() -> None:
    contrib = _evt(
        ProjectContributed(
            project_id=EntityId("project-teach"),
            actor_id=EntityId("body-ben"),
            accepted=True,
            labor_done=0,
            materials_done=1,
            item_id=EntityId("item-plank"),
        ),
        tick=6,
        actor="body-ben",
        schema=19,
    )
    evidence = _project(
        (InstitutionNetworkTickBatch(tick=6, resulting_revision=7, events=(contrib,)),),
        study=InstitutionStudySpec(
            material_requirements={"project-teach": "resources:project-teach:plank"}
        ),
    )
    assert [use for use in evidence.uses if use.lane is InstitutionLane.RESOURCES] == []


def test_skills_lane_requires_teach_occurrence_and_acquisition() -> None:
    craft = _evt(
        ItemCrafted(
            recipe_id=RecipeId("craft_tool"),
            created_item_id=EntityId("item-tool"),
            resulting_holder_id=EntityId("body-ben"),
            duration_ticks=1,
            success=True,
        ),
        tick=12,
        actor="body-ben",
        schema=6,
    )
    knowledge = (
        InstitutionKnowledgeProvenanceRow(
            owner_agent_id="ben",
            teacher_agent_id="ada",
            capability_anchor="craft_tool",
            teach_occurrence_id="evt-5-0",
            acquired_tick=6,
            active=True,
            recipe_id="craft_tool",
        ),
    )
    evidence = _project(
        (InstitutionNetworkTickBatch(tick=12, resulting_revision=13, events=(craft,)),),
        knowledge=knowledge,
        study=InstitutionStudySpec(recipe_capabilities={"craft_tool": "craft_tool"}),
    )
    skills = [use for use in evidence.uses if use.lane is InstitutionLane.SKILLS]
    assert len(skills) == 1

    no_knowledge = _project(
        (InstitutionNetworkTickBatch(tick=12, resulting_revision=13, events=(craft,)),),
        study=InstitutionStudySpec(recipe_capabilities={"craft_tool": "craft_tool"}),
    )
    assert [
        use for use in no_knowledge.uses if use.lane is InstitutionLane.SKILLS
    ] == []


def test_services_lane_contribution_then_benefit() -> None:
    contrib = _evt(
        ProjectContributed(
            project_id=EntityId("project-archive"),
            actor_id=EntityId("body-ada"),
            accepted=True,
            labor_done=1,
            materials_done=0,
        ),
        tick=4,
        actor="body-ada",
        schema=19,
    )
    benefit = _evt(
        PublicGoodBenefit(
            project_id=EntityId("project-archive"),
            actor_id=EntityId("body-ben"),
            project_kind="store",
            benefit_code="shelter",
            source="command",
            integrity_millis=1000,
        ),
        tick=10,
        actor="body-ben",
        schema=20,
    )
    evidence = _project(
        (
            InstitutionNetworkTickBatch(
                tick=4, resulting_revision=5, events=(contrib,)
            ),
            InstitutionNetworkTickBatch(
                tick=10, resulting_revision=11, events=(benefit,)
            ),
        )
    )
    services = [use for use in evidence.uses if use.lane is InstitutionLane.SERVICES]
    assert len(services) == 1


def test_roles_lane_recognized_mandate_then_contribution() -> None:
    # Mandate owner (archive/ada) accredits teaching member body-ben for
    # project-teach; the contribution is attributed to the teaching consumer.
    contrib = _evt(
        ProjectContributed(
            project_id=EntityId("project-teach"),
            actor_id=EntityId("body-ben"),
            accepted=True,
            labor_done=1,
            materials_done=0,
        ),
        tick=7,
        actor="body-ben",
        schema=19,
    )
    archive, teaching = _harvest_pair()
    archive = OrganizationHarvestRows(
        owner=archive.owner,
        concepts=archive.concepts,
        members=archive.members,
        records=archive.records,
        resources=archive.resources,
        roles=(
            OrganizationRoleRow(
                owner_id="ada",
                organization_id="orgc-archive",
                office_id="project-teach",
                function="represent",
                context_key="project-teach",
                occupant_ids=("body-ben",),
                status="active",
                first_tick=0,
                last_tick=63,
            ),
        ),
        goals=archive.goals,
    )
    mandate = InstitutionMandateRow(
        owner_agent_id="ada",
        representative_entity_id="body-ben",
        status="recognized",
        scope_subject="project-teach",
        first_tick=0,
        last_tick=63,
    )
    batches = (
        InstitutionNetworkTickBatch(tick=7, resulting_revision=8, events=(contrib,)),
    )
    snapshots = tuple(
        _snapshot((archive, teaching), tick=tick, mandates=(mandate,))
        for tick in range(8)
    )
    evidence = project_institution_network_evidence(
        InstitutionNetworkProjectionRequest(
            run_id=_PROJ_RUN,
            config_fingerprint="cfg-proj",
            batches=batches,
            snapshots=snapshots,
            entity_to_agent={"body-ada": "ada", "body-ben": "ben"},
        )
    )
    roles = [use for use in evidence.uses if use.lane is InstitutionLane.ROLES]
    assert len(roles) == 1


def test_observed_shortage_then_use_emits_requirement() -> None:
    shortage = _evt(
        ProjectShortage(
            project_id=EntityId("project-teach"),
            actor_id=EntityId("body-ben"),
            shortage_count=1,
        ),
        tick=2,
        actor="body-ben",
        schema=19,
    )
    given = _evt(
        Given(
            recipient_id=EntityId("body-ben"),
            item_id=EntityId("item-plank"),
            resulting_holder_id=EntityId("body-ben"),
        ),
        tick=3,
        actor="body-ada",
        schema=6,
    )
    contrib = _evt(
        ProjectContributed(
            project_id=EntityId("project-teach"),
            actor_id=EntityId("body-ben"),
            accepted=True,
            labor_done=0,
            materials_done=1,
            item_id=EntityId("item-plank"),
        ),
        tick=5,
        actor="body-ben",
        schema=19,
    )
    evidence = _project(
        (
            InstitutionNetworkTickBatch(
                tick=2, resulting_revision=3, events=(shortage,)
            ),
            InstitutionNetworkTickBatch(tick=3, resulting_revision=4, events=(given,)),
            InstitutionNetworkTickBatch(
                tick=5, resulting_revision=6, events=(contrib,)
            ),
        ),
        study=InstitutionStudySpec(
            material_requirements={"project-teach": "resources:project-teach:plank"}
        ),
    )
    assert any(
        row.support is InstitutionRequirementSupport.OBSERVED_MISSING_INPUT
        for row in evidence.requirements
    )


def test_mismatched_repository_is_near_miss() -> None:
    deposit = _evt(
        RepositoryMemberDeposited(
            repository_id=EntityId("repo-1"),
            artifact_id=EntityId("artifact-1"),
            member_count=1,
            actor_id=EntityId("body-ada"),
            success=True,
        ),
        tick=4,
        actor="body-ada",
        schema=14,
    )
    retrieve = _evt(
        RepositoryMemberRetrieved(
            repository_id=EntityId("repo-2"),
            artifact_id=EntityId("artifact-1"),
            member_count=1,
            actor_id=EntityId("body-ben"),
            hold=True,
            success=True,
        ),
        tick=8,
        actor="body-ben",
        schema=14,
    )
    evidence = _project(
        (
            InstitutionNetworkTickBatch(
                tick=4, resulting_revision=5, events=(deposit,)
            ),
            InstitutionNetworkTickBatch(
                tick=8, resulting_revision=9, events=(retrieve,)
            ),
        )
    )
    assert evidence.uses == ()


def test_death_emits_scoped_or_last_executor_loss() -> None:
    death = _evt(
        Died(
            body_id=EntityId("body-ada"),
            death_cause=DeathCause.COMBINED_NEEDS,
            resulting_life_status=LifeStatus.DEAD,
        ),
        tick=20,
        actor="body-ada",
        schema=6,
    )
    evidence = _project(
        (InstitutionNetworkTickBatch(tick=20, resulting_revision=21, events=(death,)),),
    )
    assert len(evidence.losses) == 1
    assert evidence.losses[0].basis in {
        InstitutionLossBasis.LAST_EXECUTOR_DEATH,
        InstitutionLossBasis.SCOPED_FUNCTION_INTERRUPTION,
        InstitutionLossBasis.ORGANIZATION_WIDE_EXECUTOR_LOSS,
    }


def test_controlled_withholding_trial_binds_requirement() -> None:
    given = _evt(
        Given(
            recipient_id=EntityId("body-ben"),
            item_id=EntityId("item-plank"),
            resulting_holder_id=EntityId("body-ben"),
        ),
        tick=3,
        actor="body-ada",
        schema=6,
    )
    contrib = _evt(
        ProjectContributed(
            project_id=EntityId("project-teach"),
            actor_id=EntityId("body-ben"),
            accepted=True,
            labor_done=0,
            materials_done=1,
            item_id=EntityId("item-plank"),
        ),
        tick=6,
        actor="body-ben",
        schema=19,
    )
    evidence = _project(
        (
            InstitutionNetworkTickBatch(tick=3, resulting_revision=4, events=(given,)),
            InstitutionNetworkTickBatch(
                tick=6, resulting_revision=7, events=(contrib,)
            ),
        ),
        study=InstitutionStudySpec(
            material_requirements={"project-teach": "resources:project-teach:plank"},
            paired_trials=(
                InstitutionPairedTrial(
                    trial_id="trial-1",
                    slot_key="resources:project-teach:plank",
                    available_use_key_material=(),
                    comparison_token_parts=("wait", "arm"),
                    support_tick=6,
                ),
            ),
        ),
    )
    assert any(
        row.support is InstitutionRequirementSupport.CONTROLLED_WITHHOLDING
        for row in evidence.requirements
    )
