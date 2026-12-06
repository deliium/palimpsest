"""Pure private world transformations for V4-65 researcher boundary treatments.

These helpers never run an action, mint an event, or write an owner belief. The
trusted engine applies exactly one candidate transformation to a freshly
restored child base at a verified fork boundary. Native custody, integrity,
route, disease, infrastructure, and life invariants still apply.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import Final

from world._disease import DiseaseConditionRow, DiseasePhase
from world._infrastructure import _status_for
from world._state import WorldState, rebuild_world_state
from world.artifacts import (
    ArtifactContent,
    InformationArtifact,
    RecordIntegrity,
    artifact_kind_is_durable_capable,
    marks_sha256,
)
from world.identifiers import EntityId, require_stable_id
from world.infrastructure import InfrastructureStatus
from world.models import AgentBody, LifeStatus
from world.repositories import (
    KnowledgeRepository,
    RepositoryMembershipOverride,
    RepositoryStatus,
)
from world.travel_network import RouteCondition, RouteStatus
from world.values import Health

__all__ = [
    "CausalBoundaryResult",
    "alter_institution_membership",
    "close_route",
    "destroy_archive",
    "destroy_technology_source",
    "introduce_disease",
    "marks_sha256",
    "preserve_technology_source",
    "remove_infrastructure",
    "remove_mediator",
    "replace_record_marks",
]

_LOG: Final[logging.Logger] = logging.getLogger("world._causal_boundary")

_CLOSURE_REASON_CODE: Final[str] = "causal_research_closure"


@dataclass(frozen=True, slots=True)
class CausalBoundaryResult:
    """One candidate child-base transformation or a reasoned no-op."""

    state: WorldState
    status: str
    reason_code: str | None = None
    membership_override: RepositoryMembershipOverride | None = None

    def __post_init__(self) -> None:
        if type(self.state) is not WorldState:
            raise TypeError("CausalBoundaryResult.state must be WorldState")
        if self.status not in {"applied", "no_effect", "rejected"}:
            raise ValueError("CausalBoundaryResult.status is not closed")
        if self.reason_code is not None and not isinstance(self.reason_code, str):
            raise TypeError("CausalBoundaryResult.reason_code must be str or None")


def _reject(state: WorldState, code: str) -> CausalBoundaryResult:
    _LOG.debug(
        "causal_boundary_rejected reason_code=%s tick=%s",
        code,
        state.revision.value,
    )
    return CausalBoundaryResult(state=state, status="rejected", reason_code=code)


def _no_effect(state: WorldState, code: str) -> CausalBoundaryResult:
    _LOG.debug("causal_boundary_no_effect reason_code=%s", code)
    return CausalBoundaryResult(state=state, status="no_effect", reason_code=code)


def _applied(
    state: WorldState,
    *,
    override: RepositoryMembershipOverride | None = None,
) -> CausalBoundaryResult:
    return CausalBoundaryResult(
        state=state, status="applied", membership_override=override
    )


def _body(state: WorldState, entity_id: EntityId) -> AgentBody | None:
    return state.bodies.get(entity_id)


def _journey_participants(state: WorldState) -> frozenset[EntityId]:
    participants: set[EntityId] = set()
    for journey in state.journeys or ():
        actor = getattr(journey, "actor_id", None)
        if type(actor) is EntityId:
            participants.add(actor)
        traveller = getattr(journey, "entity_id", None)
        if type(traveller) is EntityId:
            participants.add(traveller)
    return frozenset(participants)


def destroy_archive(state: WorldState, repository_id: EntityId) -> CausalBoundaryResult:
    """Tombstone one live repository and release its records where it stood."""
    if type(state) is not WorldState:
        raise TypeError("state must be WorldState")
    if type(repository_id) is not EntityId:
        raise TypeError("repository_id must be EntityId")
    repository = state.repositories.get(repository_id)
    if repository is None:
        return _reject(state, "target_missing")
    if repository.status is RepositoryStatus.DESTROYED:
        return _reject(state, "target_destroyed")
    if state.artifacts and any(
        repository_id == artifact.custodian_repository_id
        for artifact in state.artifacts.values()
    ):
        pass
    artifacts = dict(state.artifacts)
    for member_id in repository.member_artifact_ids:
        member = artifacts.get(member_id)
        if member is None:
            continue
        artifacts[member_id] = replace(
            member,
            custodian_repository_id=None,
            holder_id=None,
            location_id=repository.location_id,
        )
    destroyed = replace(
        repository,
        status=RepositoryStatus.DESTROYED,
        member_artifact_ids=(),
    )
    repositories = dict(state.repositories)
    repositories[repository_id] = destroyed
    next_state = rebuild_world_state(
        state, artifacts=artifacts, repositories=repositories
    )
    _LOG.info(
        "causal_archive_destroyed repository_id=%s released_members=%s",
        repository_id.value,
        len(repository.member_artifact_ids),
    )
    return _applied(next_state)


def replace_record_marks(
    state: WorldState,
    *,
    artifact_id: EntityId,
    expected_marks_sha256: str,
    replacement_marks: tuple[str, ...],
) -> CausalBoundaryResult:
    """Replace only the marks of one live durable record after digest proof."""
    if type(artifact_id) is not EntityId:
        raise TypeError("artifact_id must be EntityId")
    if not isinstance(expected_marks_sha256, str) or len(expected_marks_sha256) != 64:
        raise ValueError("expected_marks_sha256 must be sha256 hex")
    artifact = state.artifacts.get(artifact_id)
    if artifact is None:
        return _reject(state, "target_missing")
    if artifact.integrity is RecordIntegrity.DESTROYED:
        return _reject(state, "target_destroyed")
    if marks_sha256(artifact.content.marks) != expected_marks_sha256:
        return _reject(state, "record_precondition_mismatch")
    if artifact.content.marks == replacement_marks:
        return _no_effect(state, "no_effect")
    try:
        content = ArtifactContent(
            marks=replacement_marks, relations=artifact.content.relations
        )
    except ValueError:
        return _reject(state, "invalid_payload")
    updated = replace(
        artifact,
        content=content,
        content_revision=artifact.content_revision + 1,
    )
    artifacts = dict(state.artifacts)
    artifacts[artifact_id] = updated
    next_state = rebuild_world_state(state, artifacts=artifacts)
    _LOG.info(
        "causal_record_marks_replaced artifact_id=%s prior_revision=%s "
        "next_revision=%s",
        artifact_id.value,
        artifact.content_revision,
        updated.content_revision,
    )
    return _applied(next_state)


def _require_technology_source(
    state: WorldState, artifact_id: EntityId
) -> InformationArtifact | CausalBoundaryResult:
    artifact = state.artifacts.get(artifact_id)
    if artifact is None:
        return _reject(state, "target_missing")
    if not artifact_kind_is_durable_capable(artifact.kind):
        return _reject(state, "technology_anchor_unverified")
    if artifact.record_genre is None:
        return _reject(state, "technology_anchor_unverified")
    if artifact.integrity is RecordIntegrity.DESTROYED:
        return _reject(state, "target_destroyed")
    return artifact


def preserve_technology_source(
    state: WorldState, *, artifact_id: EntityId
) -> CausalBoundaryResult:
    """Stabilize one damaged technology-bearing record to ``INTACT``."""
    result = _require_technology_source(state, artifact_id)
    if isinstance(result, CausalBoundaryResult):
        return result
    artifact = result
    if artifact.integrity is RecordIntegrity.INTACT:
        return _no_effect(state, "no_effect")
    updated = replace(artifact, integrity=RecordIntegrity.INTACT)
    artifacts = dict(state.artifacts)
    artifacts[artifact_id] = updated
    next_state = rebuild_world_state(state, artifacts=artifacts)
    _LOG.info(
        "causal_technology_source_preserved artifact_id=%s prior_integrity=%s",
        artifact_id.value,
        artifact.integrity.value,
    )
    return _applied(next_state)


def destroy_technology_source(
    state: WorldState, *, artifact_id: EntityId
) -> CausalBoundaryResult:
    """Apply the native tombstone fields to one technology-bearing record."""
    result = _require_technology_source(state, artifact_id)
    if isinstance(result, CausalBoundaryResult):
        return result
    artifact = result
    updated = replace(
        artifact,
        integrity=RecordIntegrity.DESTROYED,
        location_id=None,
        holder_id=None,
        custodian_repository_id=None,
    )
    artifacts = dict(state.artifacts)
    artifacts[artifact_id] = updated
    next_state = rebuild_world_state(state, artifacts=artifacts)
    _LOG.info(
        "causal_technology_source_destroyed artifact_id=%s prior_integrity=%s",
        artifact_id.value,
        artifact.integrity.value,
    )
    return _applied(next_state)


def alter_institution_membership(
    state: WorldState,
    *,
    repository_id: EntityId,
    entity_id: EntityId,
    operation: str,
) -> CausalBoundaryResult:
    """Grant or revoke one physical founder-list eligibility for ``[F,H)``."""
    if operation not in {"add", "remove"}:
        raise ValueError("operation must be add or remove")
    repository = state.repositories.get(repository_id)
    if repository is None:
        return _reject(state, "target_missing")
    if repository.status is RepositoryStatus.DESTROYED:
        return _reject(state, "target_destroyed")
    if _body(state, entity_id) is None:
        return _reject(state, "target_missing")
    if repository.access_mode.value != "founder_list":
        return _reject(state, "invalid_membership_fixture")
    present = entity_id in repository.founder_ids
    if operation == "add" and present:
        return _no_effect(state, "no_effect")
    if operation == "remove" and not present:
        return _no_effect(state, "no_effect")
    override = RepositoryMembershipOverride(
        repository_id=repository_id, entity_id=entity_id, operation=operation
    )
    _LOG.info(
        "causal_membership_override repository_id=%s operation=%s",
        repository_id.value,
        operation,
    )
    return _applied(state, override=override)


def close_route(
    state: WorldState,
    *,
    origin_id: EntityId,
    destination_id: EntityId,
    tick: int,
) -> CausalBoundaryResult:
    """Install one native ``CLOSED`` row on an existing open undirected edge."""
    if type(origin_id) is not EntityId or type(destination_id) is not EntityId:
        raise TypeError("route endpoints must be EntityId")
    if origin_id == destination_id:
        raise ValueError("route endpoints must differ")
    current = state.travel_network
    if current is None:
        return _reject(state, "channel_inactive")
    left, right = sorted((origin_id, destination_id), key=lambda item: item.value)
    key = (left.value, right.value)
    conditions = current.values() if isinstance(current, dict) else current
    updated_rows: list[RouteCondition] = []
    found = False
    for row in conditions:
        row_key = tuple(
            sorted((row.origin_id.value, row.destination_id.value))
        )
        if row_key != key:
            updated_rows.append(row)
            continue
        found = True
        if row.status is RouteStatus.CLOSED:
            return _no_effect(state, "no_effect")
        if origin_id in _journey_participants(state) or destination_id in (
            _journey_participants(state)
        ):
            return _reject(state, "route_in_use")
        updated_rows.append(
            replace(
                row,
                status=RouteStatus.CLOSED,
                reason_codes=(_CLOSURE_REASON_CODE,),
                as_of_tick=tick,
            )
        )
    if not found:
        return _reject(state, "target_missing")
    next_state = rebuild_world_state(state, travel_network=tuple(updated_rows))
    _LOG.info(
        "causal_route_closed origin_id=%s destination_id=%s tick=%s",
        left.value,
        right.value,
        tick,
    )
    return _applied(next_state)


def introduce_disease(
    state: WorldState,
    *,
    agent_entity_id: EntityId,
    tick: int,
    latent_ticks: int,
) -> CausalBoundaryResult:
    """Seed one configured latent condition for a living settled body."""
    if state.disease_state is None:
        return _reject(state, "channel_inactive")
    if isinstance(latent_ticks, bool) or type(latent_ticks) is not int:
        raise TypeError("latent_ticks must be int")
    if latent_ticks < 1:
        raise ValueError("latent_ticks must be >= 1")
    body = _body(state, agent_entity_id)
    if body is None:
        return _reject(state, "target_missing")
    if body.life_status is not LifeStatus.ALIVE:
        return _reject(state, "target_already_dead")
    if agent_entity_id in _journey_participants(state):
        return _reject(state, "target_not_settled")
    if agent_entity_id in state.disease_state:
        return _reject(state, "disease_present")
    rows = dict(state.disease_state)
    rows[agent_entity_id] = DiseaseConditionRow(
        phase=DiseasePhase.LATENT,
        due_tick=tick + latent_ticks,
    )
    next_state = rebuild_world_state(state, disease_state=rows)
    _LOG.info(
        "causal_disease_introduced entity_id=%s due_tick=%s",
        agent_entity_id.value,
        tick + latent_ticks,
    )
    return _applied(next_state)


def remove_mediator(state: WorldState, *, entity_id: EntityId) -> CausalBoundaryResult:
    """Apply terminal body state to one narrowly eligible fixture actor."""
    body = _body(state, entity_id)
    if body is None:
        return _reject(state, "target_missing")
    if body.life_status is not LifeStatus.ALIVE:
        return _reject(state, "target_already_dead")
    if entity_id in _journey_participants(state):
        return _reject(state, "target_has_dependents")
    if body.inventory:
        return _reject(state, "target_has_dependents")
    if any(job.actor_id == entity_id for job in state.production_jobs.values()):
        return _reject(state, "target_has_dependents")
    dead = replace(body, health=Health(0.0), life_status=LifeStatus.DEAD)
    bodies = dict(state.bodies)
    bodies[entity_id] = dead
    next_state = rebuild_world_state(state, bodies=bodies)
    _LOG.info("causal_mediator_removed entity_id=%s", entity_id.value)
    return _applied(next_state)


def remove_infrastructure(
    state: WorldState, *, asset_id: EntityId
) -> CausalBoundaryResult:
    """Apply the native by-ID zero-integrity destruction seam to one asset."""
    current = state.infrastructure
    if current is None:
        return _reject(state, "channel_inactive")
    asset = current.get(asset_id)
    if asset is None:
        return _reject(state, "infrastructure_missing")
    if asset.status is InfrastructureStatus.DESTROYED or asset.integrity <= 0.0:
        return _reject(state, "target_destroyed")
    destroyed = replace(
        asset,
        integrity=0.0,
        status=_status_for(asset.kind, 0.0),
    )
    if destroyed.status is not InfrastructureStatus.DESTROYED:
        return _reject(state, "infrastructure_missing")
    merged = dict(current)
    merged[asset_id] = destroyed
    next_state = rebuild_world_state(state, infrastructure=merged)
    _LOG.info(
        "causal_infrastructure_removed asset_id=%s kind=%s",
        asset_id.value,
        destroyed.kind.value,
    )
    return _applied(next_state)


def require_repository_id(value: object) -> EntityId:
    """Small validated alias helper for preset fixture code."""
    return EntityId(require_stable_id("repository_id", value))


def require_entity_id(value: object) -> EntityId:
    """Small validated alias helper for preset fixture code."""
    return EntityId(require_stable_id("entity_id", value))


def require_artifact_id(value: object) -> EntityId:
    """Small validated alias helper for preset fixture code."""
    return EntityId(require_stable_id("artifact_id", value))


def _repository_member_ids(repository: KnowledgeRepository) -> tuple[EntityId, ...]:
    return tuple(repository.member_artifact_ids)
