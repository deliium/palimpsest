# mypy: disable-error-code="union-attr"
"""Trusted projection of institutional dependency evidence.

Finalized receipts and as-of owner snapshots are joined into the detached
``InstitutionNetworkEvidence`` contract. Attribution is pre-action and exact;
ambiguous candidates never fabricate edges.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from analysis.institution_networks_evidence import (
    MAX_INSTITUTION_NETWORK_ACTORS,
    MAX_INSTITUTION_NETWORK_ATTRIBUTION_ROWS,
    MAX_INSTITUTION_NETWORK_BUFFERED_EVENTS,
    MAX_INSTITUTION_NETWORK_HORIZON,
    MAX_INSTITUTION_NETWORK_PAIRED_TRIALS,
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
)
from analysis.organization_contract import OrganizationAnalysisError
from analysis.organization_detection import (
    detect_organization_candidates_with_contributors,
)
from analysis.organization_evidence import (
    ANCHOR_FAMILIES,
    OrganizationWindowEvidence,
)
from analysis.organization_identity import assign_organization_identities
from analysis.organizations import OrganizationHarvestRows
from world.events import (
    Died,
    ExchangeCompleted,
    Given,
    ItemCrafted,
    ProjectContributed,
    ProjectShortage,
    PublicGoodBenefit,
    RepositoryMemberDeposited,
    RepositoryMemberRetrieved,
    WorldEvent,
)

__all__ = [
    "INSTITUTION_NETWORK_WINDOW_TICKS",
    "InstitutionKnowledgeProvenanceRow",
    "InstitutionMandateRow",
    "InstitutionNetworkOwnerSnapshot",
    "InstitutionNetworkProjectionRequest",
    "InstitutionNetworkTickBatch",
    "InstitutionOperatingBundle",
    "InstitutionPairedTrial",
    "InstitutionStudySpec",
    "project_institution_network_evidence",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.institution_networks_evidence"
)

INSTITUTION_NETWORK_WINDOW_TICKS: Final[int] = 32
_PARTICIPANT_STATUSES: Final[frozenset[str]] = frozenset({"perceived", "explicit"})


@dataclass(frozen=True, slots=True)
class InstitutionNetworkTickBatch:
    """Verified committed events for one occurrence tick."""

    tick: int
    resulting_revision: int
    events: tuple[WorldEvent, ...]


@dataclass(frozen=True, slots=True)
class InstitutionKnowledgeProvenanceRow:
    """Narrow finalized practical-knowledge provenance for the skills lane."""

    owner_agent_id: str
    teacher_agent_id: str
    capability_anchor: str
    teach_occurrence_id: str
    acquired_tick: int
    active: bool
    recipe_id: str | None = None


@dataclass(frozen=True, slots=True)
class InstitutionMandateRow:
    """Recognized, unrevoked representation mandate usable for the roles lane."""

    owner_agent_id: str
    representative_entity_id: str
    status: str
    scope_subject: str
    first_tick: int
    last_tick: int


@dataclass(frozen=True, slots=True)
class InstitutionNetworkOwnerSnapshot:
    """Owner evidence visible before occurrence tick ``standing_before_tick``."""

    standing_before_tick: int
    harvest_rows: tuple[OrganizationHarvestRows, ...]
    mandates: tuple[InstitutionMandateRow, ...] = ()
    knowledge: tuple[InstitutionKnowledgeProvenanceRow, ...] = ()
    living_entity_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class InstitutionPairedTrial:
    """Trusted paired-run comparison identity for controlled withholding."""

    trial_id: str
    slot_key: str
    available_use_key_material: tuple[str, ...]
    comparison_token_parts: tuple[str, ...]
    support_tick: int


@dataclass(frozen=True, slots=True)
class InstitutionOperatingBundle:
    """Declared indispensable slots and outgoing provider incidences."""

    node_id: str
    indispensable_slot_keys: tuple[str, ...]
    outgoing_slot_keys: tuple[str, ...]
    workflow_assumptions: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class InstitutionStudySpec:
    """Optional study inventory and paired trials."""

    slot_inventory: tuple[str, ...] = ()
    paired_trials: tuple[InstitutionPairedTrial, ...] = ()
    bundles: tuple[InstitutionOperatingBundle, ...] = ()
    material_requirements: Mapping[str, str] | None = None
    recipe_capabilities: Mapping[str, str] | None = None


@dataclass(frozen=True, slots=True)
class InstitutionNetworkProjectionRequest:
    """Trusted finalized inputs for one sealed evidence projection."""

    run_id: str
    config_fingerprint: str
    batches: tuple[InstitutionNetworkTickBatch, ...]
    snapshots: tuple[InstitutionNetworkOwnerSnapshot, ...]
    entity_to_agent: Mapping[str, str]
    study: InstitutionStudySpec | None = None
    seal_reason: str | None = None


@dataclass(frozen=True, slots=True)
class _CandidateView:
    organization_id: str
    candidate_key: str
    window_index: int
    member_entity_ids: frozenset[str]
    core_member_entity_ids: frozenset[str]
    goal_anchors: frozenset[str]
    resource_anchors: frozenset[str]
    record_anchors: frozenset[str]
    procedure_anchors: frozenset[str]
    role_anchors: frozenset[str]
    local_concepts: frozenset[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class _WindowIndex:
    window_index: int
    start_tick: int
    end_tick: int
    candidates: tuple[_CandidateView, ...]


def project_institution_network_evidence(
    request: InstitutionNetworkProjectionRequest,
) -> InstitutionNetworkEvidence:
    """Project finalized receipts into sealed institutional-network evidence."""

    if type(request) is not InstitutionNetworkProjectionRequest:
        raise InstitutionNetworkEvidenceError("institution_networks_invalid_input")
    run_id = request.run_id
    config_fingerprint = request.config_fingerprint
    batches = tuple(sorted(request.batches, key=lambda item: item.tick))
    snapshots = tuple(
        sorted(request.snapshots, key=lambda item: item.standing_before_tick)
    )
    entity_to_agent = {
        str(key): str(value) for key, value in request.entity_to_agent.items()
    }
    study = request.study

    high_water = 0
    if batches:
        high_water = max(batch.tick for batch in batches)
    if high_water > MAX_INSTITUTION_NETWORK_HORIZON:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")

    event_count = sum(len(batch.events) for batch in batches)
    if event_count > MAX_INSTITUTION_NETWORK_BUFFERED_EVENTS:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")

    actors = set(entity_to_agent.values())
    if len(actors) > MAX_INSTITUTION_NETWORK_ACTORS:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")

    attribution_rows = sum(len(snapshot.harvest_rows) for snapshot in snapshots)
    if attribution_rows > MAX_INSTITUTION_NETWORK_ATTRIBUTION_ROWS:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")

    paired_trial_count = 0 if study is None else len(study.paired_trials)
    if paired_trial_count > MAX_INSTITUTION_NETWORK_PAIRED_TRIALS:
        raise InstitutionNetworkEvidenceError("institution_networks_cap_overflow")

    windows, lane_reasons = _build_windows(snapshots, high_water)
    uses: list[InstitutionUse] = []
    requirements: list[InstitutionRequirementWitness] = []
    losses: list[InstitutionLoss] = []
    pending_shortages: list[WorldEvent] = []
    ambiguous = "ambiguous_attribution" in {
        reason.value for reasons in lane_reasons.values() for reason in reasons
    }

    snapshot_by_tick = {
        snapshot.standing_before_tick: snapshot for snapshot in snapshots
    }
    material_requirements = (
        {}
        if study is None or study.material_requirements is None
        else dict(study.material_requirements)
    )
    recipe_capabilities = (
        {}
        if study is None or study.recipe_capabilities is None
        else dict(study.recipe_capabilities)
    )

    for batch in batches:
        snapshot = snapshot_by_tick.get(batch.tick)
        if snapshot is None:
            for lane in InstitutionLane:
                lane_reasons[lane].add(InstitutionSourceCoverageReason.MISSING_SOURCE)
            continue
        window = _window_for_tick(windows, batch.tick)
        for event in batch.events:
            if type(event.details) is ProjectShortage:
                pending_shortages.append(event)
                continue
            emitted = _project_event(
                event,
                run_id=run_id,
                snapshot=snapshot,
                window=window,
                entity_to_agent=entity_to_agent,
                material_requirements=material_requirements,
                recipe_capabilities=recipe_capabilities,
                all_batches=batches,
                windows=windows,
            )
            uses.extend(emitted[0])
            requirements.extend(emitted[1])
            losses.extend(emitted[2])
            if emitted[3]:
                ambiguous = True
                for lane in InstitutionLane:
                    lane_reasons[lane].add(
                        InstitutionSourceCoverageReason.AMBIGUOUS_ATTRIBUTION
                    )

    for shortage in pending_shortages:
        details = shortage.details
        if type(details) is not ProjectShortage:
            continue
        window = _window_for_tick(windows, shortage.tick)
        emitted = _project_shortage_requirement(
            shortage,
            details,
            run_id=run_id,
            window=window,
            material_requirements=material_requirements,
            all_batches=batches,
            windows=windows,
            existing_uses=uses,
        )
        requirements.extend(emitted[1])
        if emitted[3]:
            for lane in InstitutionLane:
                lane_reasons[lane].add(
                    InstitutionSourceCoverageReason.AMBIGUOUS_ATTRIBUTION
                )

    if study is not None:
        for trial in study.paired_trials:
            requirement = _requirement_from_trial(trial, uses=uses, run_id=run_id)
            if requirement is not None:
                requirements.append(requirement)

    lane_coverage = _coverage_rows(
        high_water=high_water,
        lane_reasons=lane_reasons,
        uses=uses,
    )
    evidence = InstitutionNetworkEvidence(
        run_id=run_id,
        config_fingerprint=config_fingerprint,
        finalized_high_water_tick=high_water,
        lane_coverage=lane_coverage,
        uses=tuple(uses),
        requirements=tuple(requirements),
        losses=tuple(losses),
        actor_count=len(actors),
        buffered_event_count=event_count,
        attribution_row_count=attribution_rows,
        paired_trial_count=paired_trial_count,
        seal_reason=request.seal_reason,
    )
    _LOG.info(
        "institution_networks_projected run_id=%s high_water=%s uses=%s "
        "requirements=%s losses=%s ambiguous=%s",
        run_id,
        high_water,
        len(evidence.uses),
        len(evidence.requirements),
        len(evidence.losses),
        ambiguous,
    )
    return evidence


def _coverage_rows(
    *,
    high_water: int,
    lane_reasons: Mapping[InstitutionLane, set[InstitutionSourceCoverageReason]],
    uses: Sequence[InstitutionUse],
) -> tuple[InstitutionLaneCoverage, ...]:
    rows: list[InstitutionLaneCoverage] = []
    for lane in InstitutionLane:
        reasons = tuple(
            sorted(lane_reasons.get(lane, set()), key=lambda item: item.value)
        )
        if reasons:
            status = (
                InstitutionCoverageStatus.UNAVAILABLE
                if InstitutionSourceCoverageReason.CHANNEL_OFF in reasons
                and len(reasons) == 1
                and not any(use.lane is lane for use in uses)
                else InstitutionCoverageStatus.PARTIAL
            )
            if status is InstitutionCoverageStatus.UNAVAILABLE:
                rows.append(
                    InstitutionLaneCoverage(
                        lane=lane,
                        status=status,
                        reasons=reasons,
                        interval_start=None,
                        interval_end=None,
                    )
                )
            else:
                rows.append(
                    InstitutionLaneCoverage(
                        lane=lane,
                        status=InstitutionCoverageStatus.PARTIAL,
                        reasons=reasons,
                        interval_start=0,
                        interval_end=high_water,
                    )
                )
        else:
            rows.append(
                InstitutionLaneCoverage(
                    lane=lane,
                    status=InstitutionCoverageStatus.COMPLETE,
                    reasons=(),
                    interval_start=0,
                    interval_end=high_water,
                )
            )
    return tuple(rows)


def _build_windows(
    snapshots: Sequence[InstitutionNetworkOwnerSnapshot],
    high_water: int,
) -> tuple[
    tuple[_WindowIndex, ...],
    dict[InstitutionLane, set[InstitutionSourceCoverageReason]],
]:
    reasons: dict[InstitutionLane, set[InstitutionSourceCoverageReason]] = {
        lane: set() for lane in InstitutionLane
    }
    if not snapshots:
        for lane in InstitutionLane:
            reasons[lane].add(InstitutionSourceCoverageReason.MISSING_SOURCE)
        return (), reasons

    latest = max(snapshots, key=lambda item: item.standing_before_tick)
    harvest = latest.harvest_rows
    if not harvest:
        for lane in InstitutionLane:
            reasons[lane].add(InstitutionSourceCoverageReason.MISSING_SOURCE)
        return (), reasons

    window_count = high_water // INSTITUTION_NETWORK_WINDOW_TICKS + 1
    org_windows: list[OrganizationWindowEvidence] = []
    for index in range(window_count):
        start = index * INSTITUTION_NETWORK_WINDOW_TICKS
        end = start + INSTITUTION_NETWORK_WINDOW_TICKS - 1
        filtered = _filter_harvest(harvest, start=start, end=end)
        presence = {family: False for family in ANCHOR_FAMILIES}
        for owner in filtered:
            for family in ANCHOR_FAMILIES:
                if getattr(owner, family):
                    presence[family] = True
        org_windows.append(
            OrganizationWindowEvidence(
                window_index=index,
                start_tick=start,
                end_tick=end,
                owner_rows=filtered,
                known_person_ids=tuple(
                    sorted(
                        {
                            member.member_id
                            for owner in filtered
                            for member in owner.members
                        }
                    )
                ),
                lane_presence=tuple(sorted(presence.items())),
            )
        )
    try:
        attribution = detect_organization_candidates_with_contributors(
            tuple(org_windows)
        )
        assignment = assign_organization_identities(attribution.result)
    except OrganizationAnalysisError:
        for lane in InstitutionLane:
            reasons[lane].add(InstitutionSourceCoverageReason.AMBIGUOUS_ATTRIBUTION)
        return (), reasons

    contributor_map: dict[str, set[tuple[str, str]]] = {}
    for _, candidate_key, owner_id, concept_id in attribution.contributors:
        contributor_map.setdefault(candidate_key, set()).add((owner_id, concept_id))

    id_by_candidate = dict(assignment.candidate_ids)
    indexed: list[_WindowIndex] = []
    for window in attribution.result.windows:
        views: list[_CandidateView] = []
        for candidate in attribution.result.candidates:
            if candidate.window_index != window.window_index:
                continue
            org_id = id_by_candidate.get(candidate.candidate_key)
            if org_id is None:
                continue
            local_concepts = frozenset(
                contributor_map.get(candidate.candidate_key, ())
            )
            core_members: set[str] = set()
            for owner_id, concept_id in local_concepts:
                for owner in org_windows[window.window_index].owner_rows:
                    if owner.owner.owner_id != owner_id:
                        continue
                    for member in owner.members:
                        if member.organization_id == concept_id:
                            core_members.add(member.member_id)
            views.append(
                _CandidateView(
                    organization_id=org_id,
                    candidate_key=candidate.candidate_key,
                    window_index=candidate.window_index,
                    member_entity_ids=frozenset(candidate.member_ids),
                    core_member_entity_ids=frozenset(core_members),
                    goal_anchors=frozenset(candidate.goal_anchor_ids),
                    resource_anchors=frozenset(candidate.resource_anchor_ids),
                    record_anchors=frozenset(candidate.record_anchor_ids),
                    procedure_anchors=frozenset(candidate.procedure_anchor_ids),
                    role_anchors=frozenset(candidate.role_anchor_ids),
                    local_concepts=local_concepts,
                )
            )
        indexed.append(
            _WindowIndex(
                window_index=window.window_index,
                start_tick=window.start_tick,
                end_tick=window.end_tick,
                candidates=tuple(views),
            )
        )
    _LOG.debug(
        "institution_networks_windows windows=%s candidates=%s",
        len(indexed),
        sum(len(item.candidates) for item in indexed),
    )
    return tuple(indexed), reasons


def _filter_harvest(
    harvest: Sequence[OrganizationHarvestRows],
    *,
    start: int,
    end: int,
) -> tuple[OrganizationHarvestRows, ...]:
    filtered: list[OrganizationHarvestRows] = []
    for owner in harvest:
        concepts = tuple(
            concept
            for concept in owner.concepts
            if concept.first_tick <= end and concept.last_tick >= start
        )
        if not concepts:
            continue
        organization_ids = {concept.organization_id for concept in concepts}
        filtered.append(
            OrganizationHarvestRows(
                owner=owner.owner,
                concepts=concepts,
                members=tuple(
                    member
                    for member in owner.members
                    if member.organization_id in organization_ids
                ),
                roles=tuple(
                    row
                    for row in owner.roles
                    if row.organization_id in organization_ids
                ),
                goals=tuple(
                    row
                    for row in owner.goals
                    if row.organization_id in organization_ids
                ),
                resources=tuple(
                    row
                    for row in owner.resources
                    if row.organization_id in organization_ids
                ),
                procedures=tuple(
                    row
                    for row in owner.procedures
                    if row.organization_id in organization_ids
                ),
                records=tuple(
                    row
                    for row in owner.records
                    if row.organization_id in organization_ids
                ),
                commitments=tuple(
                    row
                    for row in owner.commitments
                    if row.organization_id in organization_ids
                ),
                identities=tuple(
                    row
                    for row in owner.identities
                    if row.organization_id in organization_ids
                ),
                windows=tuple(
                    row
                    for row in owner.windows
                    if row.organization_id in organization_ids
                ),
                lineage=owner.lineage,
            )
        )
    return tuple(filtered)


def _window_for_tick(
    windows: Sequence[_WindowIndex], tick: int
) -> _WindowIndex | None:
    for window in windows:
        if window.start_tick <= tick <= window.end_tick:
            return window
    return None


def _entity_value(value: object) -> str:
    return str(getattr(value, "value", value))


def _unique_candidate(
    window: _WindowIndex | None,
    *,
    entity_id: str,
    goal: str | None = None,
    resource: str | None = None,
    record: str | None = None,
    procedure: str | None = None,
    role: str | None = None,
    core_members_only: bool = True,
) -> tuple[_CandidateView | None, bool]:
    if window is None:
        return None, False
    matches: list[_CandidateView] = []
    for candidate in window.candidates:
        members = (
            candidate.core_member_entity_ids
            if core_members_only
            else candidate.member_entity_ids
        )
        if entity_id not in members:
            continue
        if goal is not None and goal not in candidate.goal_anchors:
            continue
        if resource is not None and resource not in candidate.resource_anchors:
            continue
        if record is not None and record not in candidate.record_anchors:
            continue
        if procedure is not None and procedure not in candidate.procedure_anchors:
            continue
        if role is not None and role not in candidate.role_anchors:
            continue
        matches.append(candidate)
    if len(matches) == 1:
        return matches[0], False
    if len(matches) > 1:
        return None, True
    return None, False


def _make_use(
    *,
    run_id: str,
    provider_id: str,
    consumer_id: str,
    lane: InstitutionLane,
    requirement_key: str,
    source_event_ids: Sequence[str],
    last_source_tick: int,
) -> InstitutionUse:
    tokens = tuple(
        derive_institution_network_token("occurrence", run_id, event_id)
        for event_id in source_event_ids
    )
    key = derive_institution_use_key(
        lane=lane,
        provider_id=provider_id,
        consumer_id=consumer_id,
        requirement_key=requirement_key,
        source_occurrence_ids=tokens,
    )
    return InstitutionUse(
        use_key=key,
        provider_id=provider_id,
        consumer_id=consumer_id,
        lane=lane,
        requirement_key=requirement_key,
        source_tokens=tokens,
        last_source_tick=last_source_tick,
        run_id=run_id,
    )


def _project_event(
    event: WorldEvent,
    *,
    run_id: str,
    snapshot: InstitutionNetworkOwnerSnapshot,
    window: _WindowIndex | None,
    entity_to_agent: Mapping[str, str],
    material_requirements: Mapping[str, str],
    recipe_capabilities: Mapping[str, str],
    all_batches: Sequence[InstitutionNetworkTickBatch],
    windows: Sequence[_WindowIndex],
) -> tuple[
    list[InstitutionUse],
    list[InstitutionRequirementWitness],
    list[InstitutionLoss],
    bool,
]:
    details = event.details
    if type(details) is RepositoryMemberRetrieved:
        return _project_records(
            event,
            details,
            run_id=run_id,
            window=window,
            all_batches=all_batches,
            windows=windows,
        )
    if type(details) is ProjectContributed and details.accepted:
        return _project_resources_or_roles(
            event,
            details,
            run_id=run_id,
            snapshot=snapshot,
            window=window,
            material_requirements=material_requirements,
            all_batches=all_batches,
            windows=windows,
        )
    if type(details) is ItemCrafted and details.success:
        return _project_skills(
            event,
            details,
            run_id=run_id,
            snapshot=snapshot,
            window=window,
            entity_to_agent=entity_to_agent,
            recipe_capabilities=recipe_capabilities,
            all_batches=all_batches,
            windows=windows,
        )
    if type(details) is PublicGoodBenefit:
        return _project_services(
            event,
            details,
            run_id=run_id,
            window=window,
            all_batches=all_batches,
            windows=windows,
        )
    if type(details) is Died:
        return _project_loss(
            event,
            details,
            run_id=run_id,
            snapshot=snapshot,
            window=window,
        )
    return [], [], [], False


def _prior_events(
    batches: Sequence[InstitutionNetworkTickBatch],
    *,
    before_tick: int,
    detail_types: tuple[type, ...],
) -> tuple[WorldEvent, ...]:
    rows: list[WorldEvent] = []
    for batch in batches:
        if batch.tick >= before_tick:
            continue
        for event in batch.events:
            if type(event.details) in detail_types:
                rows.append(event)
    return tuple(rows)


def _project_records(
    event: WorldEvent,
    details: RepositoryMemberRetrieved,
    *,
    run_id: str,
    window: _WindowIndex | None,
    all_batches: Sequence[InstitutionNetworkTickBatch],
    windows: Sequence[_WindowIndex],
) -> tuple[
    list[InstitutionUse],
    list[InstitutionRequirementWitness],
    list[InstitutionLoss],
    bool,
]:
    if not details.success:
        return [], [], [], False
    repository_id = _entity_value(details.repository_id)
    artifact_id = _entity_value(details.artifact_id)
    retriever = _entity_value(details.actor_id)
    deposits = [
        prior
        for prior in _prior_events(
            all_batches,
            before_tick=event.tick,
            detail_types=(RepositoryMemberDeposited,),
        )
        if type(prior.details) is RepositoryMemberDeposited
        and prior.details.success
        and _entity_value(prior.details.repository_id) == repository_id
        and _entity_value(prior.details.artifact_id) == artifact_id
    ]
    if not deposits:
        return [], [], [], False
    deposit = deposits[-1]
    depositor = _entity_value(deposit.details.actor_id)
    if depositor == retriever:
        return [], [], [], False
    provider_window = _window_for_tick(windows, deposit.tick)
    provider, ambiguous_provider = _unique_candidate(
        provider_window,
        entity_id=depositor,
        record=artifact_id,
    )
    # Consumer is the retriever's uniquely resolved organization; requiring the
    # same record anchor would merge provider and consumer contributions.
    consumer, ambiguous_consumer = _unique_candidate(
        window,
        entity_id=retriever,
    )
    if ambiguous_provider or ambiguous_consumer:
        return [], [], [], True
    if provider is None or consumer is None:
        return [], [], [], False
    if provider.organization_id == consumer.organization_id:
        return [], [], [], False
    use = _make_use(
        run_id=run_id,
        provider_id=provider.organization_id,
        consumer_id=consumer.organization_id,
        lane=InstitutionLane.RECORDS,
        requirement_key=f"records:{repository_id}:{artifact_id}",
        source_event_ids=(
            deposit.event_id.value,
            event.event_id.value,
        ),
        last_source_tick=event.tick,
    )
    return [use], [], [], False


def _project_resources_or_roles(
    event: WorldEvent,
    details: ProjectContributed,
    *,
    run_id: str,
    snapshot: InstitutionNetworkOwnerSnapshot,
    window: _WindowIndex | None,
    material_requirements: Mapping[str, str],
    all_batches: Sequence[InstitutionNetworkTickBatch],
    windows: Sequence[_WindowIndex],
) -> tuple[
    list[InstitutionUse],
    list[InstitutionRequirementWitness],
    list[InstitutionLoss],
    bool,
]:
    uses: list[InstitutionUse] = []
    ambiguous = False
    project_id = _entity_value(details.project_id)
    actor = _entity_value(details.actor_id)
    consumer, ambiguous_consumer = _unique_candidate(
        window, entity_id=actor, goal=project_id
    )
    if ambiguous_consumer:
        return [], [], [], True
    if consumer is None:
        return [], [], [], False

    if details.item_id is not None:
        item_id = _entity_value(details.item_id)
        transfers = [
            prior
            for prior in _prior_events(
                all_batches,
                before_tick=event.tick,
                detail_types=(Given, ExchangeCompleted),
            )
            if _transfer_delivers(prior, recipient=actor, item_id=item_id)
        ]
        if transfers:
            transfer = transfers[-1]
            provider_entity = _transfer_provider(transfer)
            provider_window = _window_for_tick(windows, transfer.tick)
            provider, ambiguous_provider = _unique_candidate(
                provider_window,
                entity_id=provider_entity,
                resource=item_id,
            )
            if ambiguous_provider:
                ambiguous = True
            elif (
                provider is not None
                and provider.organization_id != consumer.organization_id
            ):
                slot = material_requirements.get(
                    project_id, f"resources:{project_id}:material"
                )
                uses.append(
                    _make_use(
                        run_id=run_id,
                        provider_id=provider.organization_id,
                        consumer_id=consumer.organization_id,
                        lane=InstitutionLane.RESOURCES,
                        requirement_key=slot,
                        source_event_ids=(
                            transfer.event_id.value,
                            event.event_id.value,
                        ),
                        last_source_tick=event.tick,
                    )
                )

    role_use, role_ambiguous = _project_role_use(
        event,
        run_id=run_id,
        snapshot=snapshot,
        window=window,
        actor=actor,
        project_id=project_id,
        consumer=consumer,
    )
    if role_ambiguous:
        ambiguous = True
    if role_use is not None:
        uses.append(role_use)
    return uses, [], [], ambiguous


def _transfer_delivers(event: WorldEvent, *, recipient: str, item_id: str) -> bool:
    details = event.details
    if type(details) is Given:
        return (
            _entity_value(details.recipient_id) == recipient
            and _entity_value(details.item_id) == item_id
        )
    if type(details) is ExchangeCompleted:
        return item_id in {
            _entity_value(item) for item in details.take_item_ids
        } and _entity_value(details.actor_id) == recipient
    return False


def _transfer_provider(event: WorldEvent) -> str:
    details = event.details
    if type(details) is Given:
        return _entity_value(event.actor_id)
    if type(details) is ExchangeCompleted:
        return _entity_value(details.counterparty_id)
    return _entity_value(event.actor_id)


def _project_role_use(
    event: WorldEvent,
    *,
    run_id: str,
    snapshot: InstitutionNetworkOwnerSnapshot,
    window: _WindowIndex | None,
    actor: str,
    project_id: str,
    consumer: _CandidateView,
) -> tuple[InstitutionUse | None, bool]:
    mandates = [
        mandate
        for mandate in snapshot.mandates
        if mandate.representative_entity_id == actor
        and mandate.status == "recognized"
        and mandate.scope_subject == project_id
        and mandate.first_tick <= event.tick <= mandate.last_tick
    ]
    if not mandates:
        return None, False
    if len(mandates) != 1:
        return None, True
    mandate = mandates[0]
    # Provider is the organization whose owner recognizes the mandate and
    # anchors the scoped role; the representative need not be a core member.
    providers = [
        candidate
        for candidate in (window.candidates if window is not None else ())
        if any(owner == mandate.owner_agent_id for owner, _ in candidate.local_concepts)
        and mandate.scope_subject in candidate.role_anchors
    ]
    if len(providers) != 1:
        return None, len(providers) > 1
    provider = providers[0]
    if provider.organization_id == consumer.organization_id:
        return None, False
    use = _make_use(
        run_id=run_id,
        provider_id=provider.organization_id,
        consumer_id=consumer.organization_id,
        lane=InstitutionLane.ROLES,
        requirement_key=f"roles:{project_id}:mandate",
        source_event_ids=(event.event_id.value,),
        last_source_tick=event.tick,
    )
    return use, False


def _project_skills(
    event: WorldEvent,
    details: ItemCrafted,
    *,
    run_id: str,
    snapshot: InstitutionNetworkOwnerSnapshot,
    window: _WindowIndex | None,
    entity_to_agent: Mapping[str, str],
    recipe_capabilities: Mapping[str, str],
    all_batches: Sequence[InstitutionNetworkTickBatch],
    windows: Sequence[_WindowIndex],
) -> tuple[
    list[InstitutionUse],
    list[InstitutionRequirementWitness],
    list[InstitutionLoss],
    bool,
]:
    recipe_id = _entity_value(details.recipe_id)
    holder = _entity_value(details.resulting_holder_id)
    learner_agent = entity_to_agent.get(holder)
    if learner_agent is None:
        return [], [], [], False
    capability = recipe_capabilities.get(recipe_id)
    matches = [
        row
        for row in snapshot.knowledge
        if row.owner_agent_id == learner_agent
        and row.active
        and row.acquired_tick <= event.tick
        and (capability is None or row.capability_anchor == capability)
        and (row.recipe_id is None or row.recipe_id == recipe_id)
    ]
    if not matches:
        return [], [], [], False
    if len(matches) != 1:
        return [], [], [], True
    knowledge = matches[0]
    teacher_entities = [
        entity
        for entity, agent in entity_to_agent.items()
        if agent == knowledge.teacher_agent_id
    ]
    if len(teacher_entities) != 1:
        return [], [], [], len(teacher_entities) > 1
    teacher_entity = teacher_entities[0]
    # Teaching delivery must precede acquisition; occurrence id is required.
    if not knowledge.teach_occurrence_id:
        return [], [], [], False
    consumer, ambiguous_consumer = _unique_candidate(
        window, entity_id=holder, procedure=recipe_id
    )
    if consumer is None:
        consumer, ambiguous_consumer = _unique_candidate(window, entity_id=holder)
    provider_window = window
    for batch in all_batches:
        for prior in batch.events:
            if prior.event_id.value == knowledge.teach_occurrence_id:
                provider_window = _window_for_tick(windows, prior.tick)
                break
    provider, ambiguous_provider = _unique_candidate(
        provider_window, entity_id=teacher_entity
    )
    if ambiguous_provider or ambiguous_consumer:
        return [], [], [], True
    if provider is None or consumer is None:
        return [], [], [], False
    if provider.organization_id == consumer.organization_id:
        return [], [], [], False
    use = _make_use(
        run_id=run_id,
        provider_id=provider.organization_id,
        consumer_id=consumer.organization_id,
        lane=InstitutionLane.SKILLS,
        requirement_key=f"skills:{recipe_id}:{knowledge.capability_anchor}",
        source_event_ids=(knowledge.teach_occurrence_id, event.event_id.value),
        last_source_tick=event.tick,
    )
    return [use], [], [], False


def _project_services(
    event: WorldEvent,
    details: PublicGoodBenefit,
    *,
    run_id: str,
    window: _WindowIndex | None,
    all_batches: Sequence[InstitutionNetworkTickBatch],
    windows: Sequence[_WindowIndex],
) -> tuple[
    list[InstitutionUse],
    list[InstitutionRequirementWitness],
    list[InstitutionLoss],
    bool,
]:
    project_id = _entity_value(details.project_id)
    beneficiary = _entity_value(details.actor_id)
    contributions = [
        prior
        for prior in _prior_events(
            all_batches,
            before_tick=event.tick,
            detail_types=(ProjectContributed,),
        )
        if type(prior.details) is ProjectContributed
        and prior.details.accepted
        and _entity_value(prior.details.project_id) == project_id
    ]
    if not contributions:
        return [], [], [], False
    consumer, ambiguous_consumer = _unique_candidate(
        window, entity_id=beneficiary, goal=project_id
    )
    if consumer is None:
        consumer, ambiguous_consumer = _unique_candidate(window, entity_id=beneficiary)
    if ambiguous_consumer:
        return [], [], [], True
    if consumer is None:
        return [], [], [], False
    providers: list[_CandidateView] = []
    ambiguous = False
    for contribution in contributions:
        actor = _entity_value(contribution.details.actor_id)
        if actor == beneficiary:
            continue
        provider_window = _window_for_tick(windows, contribution.tick)
        provider, ambiguous_provider = _unique_candidate(
            provider_window, entity_id=actor, goal=project_id
        )
        if ambiguous_provider:
            ambiguous = True
            continue
        if provider is None:
            continue
        if provider.organization_id == consumer.organization_id:
            continue
        providers.append(provider)
    unique_providers = {item.organization_id: item for item in providers}
    if ambiguous and not unique_providers:
        return [], [], [], True
    if len(unique_providers) != 1:
        # Joint production without verified independent delivery keeps
        # alternatives open: emit no use rather than an incomplete edge.
        return [], [], [], ambiguous or len(unique_providers) > 1
    provider = next(iter(unique_providers.values()))
    contribution = next(
        item
        for item in contributions
        if _entity_value(getattr(item.details, "actor_id", None))
        in provider.member_entity_ids
    )
    use = _make_use(
        run_id=run_id,
        provider_id=provider.organization_id,
        consumer_id=consumer.organization_id,
        lane=InstitutionLane.SERVICES,
        requirement_key=f"services:{project_id}:{details.benefit_code}",
        source_event_ids=(contribution.event_id.value, event.event_id.value),
        last_source_tick=event.tick,
    )
    return [use], [], [], False


def _project_shortage_requirement(
    event: WorldEvent,
    details: ProjectShortage,
    *,
    run_id: str,
    window: _WindowIndex | None,
    material_requirements: Mapping[str, str],
    all_batches: Sequence[InstitutionNetworkTickBatch],
    windows: Sequence[_WindowIndex],
    existing_uses: Sequence[InstitutionUse],
) -> tuple[
    list[InstitutionUse],
    list[InstitutionRequirementWitness],
    list[InstitutionLoss],
    bool,
]:
    del all_batches, windows
    project_id = _entity_value(details.project_id)
    actor = _entity_value(details.actor_id)
    slot = material_requirements.get(project_id)
    if slot is None:
        return [], [], [], False
    consumer, ambiguous = _unique_candidate(window, entity_id=actor, goal=project_id)
    if ambiguous or consumer is None:
        return [], [], [], ambiguous
    matches = [
        use
        for use in existing_uses
        if use.lane is InstitutionLane.RESOURCES
        and use.requirement_key == slot
        and use.consumer_id == consumer.organization_id
        and use.last_source_tick > event.tick
    ]
    if len(matches) != 1:
        return [], [], [], False
    use = matches[0]
    denial = derive_institution_network_token(
        "witness", run_id, event.event_id.value, "shortage"
    )
    witness_key = derive_institution_network_token(
        "requirement",
        InstitutionLane.RESOURCES.value,
        consumer.organization_id,
        slot,
        InstitutionRequirementSupport.OBSERVED_MISSING_INPUT.value,
        use.use_key,
        denial,
    )
    requirement = InstitutionRequirementWitness(
        witness_key=witness_key,
        consumer_id=consumer.organization_id,
        lane=InstitutionLane.RESOURCES,
        requirement_key=slot,
        support=InstitutionRequirementSupport.OBSERVED_MISSING_INPUT,
        compatible_use_key=use.use_key,
        denial_or_comparison_token=denial,
        source_tick=event.tick,
        run_id=run_id,
    )
    return [], [requirement], [], False


def _project_loss(
    event: WorldEvent,
    details: Died,
    *,
    run_id: str,
    snapshot: InstitutionNetworkOwnerSnapshot,
    window: _WindowIndex | None,
) -> tuple[
    list[InstitutionUse],
    list[InstitutionRequirementWitness],
    list[InstitutionLoss],
    bool,
]:
    body_id = _entity_value(details.body_id)
    if window is None:
        return [], [], [], False
    matches = [
        candidate
        for candidate in window.candidates
        if body_id in candidate.core_member_entity_ids
    ]
    if len(matches) != 1:
        return [], [], [], len(matches) > 1
    candidate = matches[0]
    living = set(snapshot.living_entity_ids)
    remaining = [
        member for member in candidate.member_entity_ids if member in living
    ]
    basis = (
        InstitutionLossBasis.ORGANIZATION_WIDE_EXECUTOR_LOSS
        if not remaining
        else InstitutionLossBasis.SCOPED_FUNCTION_INTERRUPTION
    )
    if not remaining:
        basis = InstitutionLossBasis.LAST_EXECUTOR_DEATH
        # Organization-wide only when every inventoried function lost executors;
        # without a study inventory keep scoped/last-executor distinction.
        if snapshot.living_entity_ids is not None and not remaining:
            basis = InstitutionLossBasis.LAST_EXECUTOR_DEATH
    token = derive_institution_network_token(
        "occurrence", run_id, event.event_id.value
    )
    loss_key = derive_institution_network_token(
        "loss",
        candidate.organization_id,
        str(event.tick),
        basis.value,
        token,
    )
    loss = InstitutionLoss(
        loss_key=loss_key,
        node_id=candidate.organization_id,
        tick=event.tick,
        basis=basis,
        source_tokens=(token,),
        run_id=run_id,
    )
    return [], [], [loss], False


def _requirement_from_trial(
    trial: InstitutionPairedTrial,
    *,
    uses: Sequence[InstitutionUse],
    run_id: str,
) -> InstitutionRequirementWitness | None:
    matched = [
        use
        for use in uses
        if use.requirement_key == trial.slot_key and use.run_id == run_id
    ]
    if len(matched) != 1:
        return None
    use = matched[0]
    comparison = derive_institution_network_token(
        "paired_trial", run_id, trial.trial_id, *trial.comparison_token_parts
    )
    witness_key = derive_institution_network_token(
        "requirement",
        use.lane.value,
        use.consumer_id,
        use.requirement_key,
        InstitutionRequirementSupport.CONTROLLED_WITHHOLDING.value,
        use.use_key,
        comparison,
    )
    return InstitutionRequirementWitness(
        witness_key=witness_key,
        consumer_id=use.consumer_id,
        lane=use.lane,
        requirement_key=use.requirement_key,
        support=InstitutionRequirementSupport.CONTROLLED_WITHHOLDING,
        compatible_use_key=use.use_key,
        denial_or_comparison_token=comparison,
        source_tick=trial.support_tick,
        run_id=run_id,
    )
