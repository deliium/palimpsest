"""Framework-free persistence DTOs and async repository protocols.

Ownership: ``simulation`` defines immutable run/snapshot/commit contracts and
repository ports. Adapters (SQLAlchemy) live outside this package. DTO and
protocol construction is log-free; use ``persistence_diagnostic_fields`` for
safe repository/orchestration diagnostics only.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final, Protocol, TypedDict

if TYPE_CHECKING:
    from simulation.branching import BranchLineage
    from simulation.disasters_checkpoint import DisasterStateSection
    from simulation.disease_checkpoint import DiseaseCheckpointSection
    from simulation.disease_config import DiseaseMechanicsSpec
    from simulation.ecological_resources_checkpoint import (
        EcologicalResourcesCheckpointSection,
    )

from simulation.bootstrap import AgentRegistration, WorldBootstrap
from simulation.clock import Tick, require_exact_nonneg_int
from simulation.evidence import (
    ActionResolutionRecord,
    EvidenceManifest,
    GoalRevisionRecord,
)
from simulation.hierarchical_scheduler import SchedulerTickDecision
from simulation.models import (
    DERIVATION_VERSION,
    RunId,
    SimulationRunConfig,
    require_seed,
)
from simulation.run_control import (
    ExecutionLease,
    RunControlRecord,
    RunLifecycleState,
    RunLifecycleTransition,
    StreamRecord,
    StreamRecordDraft,
)
from world.artifacts import InformationArtifact
from world.collective_projects import CollectiveProject
from world.environment import ActiveHazard, EnvironmentalDynamicsSpec
from world.events import (
    EVENT_SCHEMA_REPLAY_V2,
    EVENT_SCHEMA_REPLAY_V3,
    EVENT_SCHEMA_REPLAY_V4,
    EVENT_SCHEMA_REPLAY_V5,
    EVENT_SCHEMA_REPLAY_V6,
    EVENT_SCHEMA_REPLAY_V7,
    EVENT_SCHEMA_REPLAY_V8,
    EVENT_SCHEMA_REPLAY_V9,
    EVENT_SCHEMA_REPLAY_V10,
    EVENT_SCHEMA_REPLAY_V11,
    EVENT_SCHEMA_REPLAY_V12,
    EVENT_SCHEMA_REPLAY_V13,
    EVENT_SCHEMA_REPLAY_V14,
    EVENT_SCHEMA_REPLAY_V15,
    EVENT_SCHEMA_REPLAY_V16,
    EVENT_SCHEMA_REPLAY_V17,
    EVENT_SCHEMA_REPLAY_V18,
    EVENT_SCHEMA_REPLAY_V19,
    EVENT_SCHEMA_REPLAY_V20,
    EVENT_SCHEMA_REPLAY_V21,
    EVENT_SCHEMA_REPLAY_V22,
    EVENT_SCHEMA_REPLAY_V23,
    EVENT_SCHEMA_REPLAY_V24,
    EVENT_SCHEMA_REPLAY_V25,
    EVENT_SCHEMA_REPLAY_V26,
    EVENT_SCHEMA_REPLAY_V27,
    EVENT_SCHEMA_REPLAY_V28,
    EVENT_SCHEMA_REPLAY_V29,
    WorldEvent,
    normalize_events,
)
from world.identifiers import (
    EntityId,
    WorldId,
    WorldRevision,
    require_bounded_text,
    require_stable_id,
)
from world.infrastructure import InfrastructureAsset
from world.measurement import InstrumentState, MeasurementReference
from world.models import AgentBody, Item, Location, Resource, Weather
from world.production import ProductionJob, Structure, ToolMark
from world.regions import Journey, RegionsMigrationSpec
from world.repositories import KnowledgeRepository
from world.subjective_value import ExchangeOffer
from world.travel_network import RouteCondition

_LOG: Final[logging.Logger] = logging.getLogger("simulation.persistence")


class SnapshotExtensions(TypedDict, total=False):
    """Typed optional channel rows used by canonical snapshot construction."""

    structures: Sequence[Structure]
    production_jobs: Sequence[ProductionJob]
    tool_marks: Sequence[ToolMark]
    active_hazards: Sequence[ActiveHazard]
    artifacts: Sequence[InformationArtifact]
    lifecycle_records: Sequence[object]
    kinship_edges: Sequence[object]
    dependency_need_registers: Sequence[object]
    repositories: Sequence[KnowledgeRepository]
    corpse_custody_item_ids: Sequence[EntityId]
    exchange_offers: Sequence[ExchangeOffer]
    collective_projects: Sequence[CollectiveProject]
    regions_migration: RegionsMigrationSpec | None
    journeys: Sequence[Journey] | None
    infrastructure: Sequence[InfrastructureAsset] | None
    travel_network: Sequence[RouteCondition] | None
    instrument_states: Sequence[InstrumentState]
    measurement_references: Sequence[MeasurementReference]
    disease_mechanics: DiseaseCheckpointSection
    ecological_resources: EcologicalResourcesCheckpointSection
    environmental_dynamics: EnvironmentalDynamicsSpec
    disaster_state: DisasterStateSection


# New-write versions for physical replay-v5 runs (structured communication).
# Taxonomy / accepted-set policy: see simulation.compatibility.COMPATIBILITY_MATRIX.
EVENT_SCHEMA_VERSION: Final[int] = EVENT_SCHEMA_REPLAY_V5
PROJECTOR_VERSION: Final[str] = "v2"
PERSISTENCE_CODEC_VERSION: Final[str] = "v2"

# Accepted restore/decode versions (legacy replay-v2/v3/v4 remain restorable).
ACCEPTED_EVENT_SCHEMA_VERSIONS: Final[frozenset[int]] = frozenset(
    {
        EVENT_SCHEMA_REPLAY_V2,
        EVENT_SCHEMA_REPLAY_V3,
        EVENT_SCHEMA_REPLAY_V4,
        EVENT_SCHEMA_REPLAY_V5,
        EVENT_SCHEMA_REPLAY_V6,
        EVENT_SCHEMA_REPLAY_V7,
        EVENT_SCHEMA_REPLAY_V8,
        EVENT_SCHEMA_REPLAY_V9,
        EVENT_SCHEMA_REPLAY_V10,
        EVENT_SCHEMA_REPLAY_V11,
        EVENT_SCHEMA_REPLAY_V12,
        EVENT_SCHEMA_REPLAY_V13,
        EVENT_SCHEMA_REPLAY_V14,
        EVENT_SCHEMA_REPLAY_V15,
        EVENT_SCHEMA_REPLAY_V16,
        EVENT_SCHEMA_REPLAY_V17,
        EVENT_SCHEMA_REPLAY_V18,
        EVENT_SCHEMA_REPLAY_V19,
        EVENT_SCHEMA_REPLAY_V20,
        EVENT_SCHEMA_REPLAY_V21,
        EVENT_SCHEMA_REPLAY_V22,
        EVENT_SCHEMA_REPLAY_V23,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V26,
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }
)
ACCEPTED_PROJECTOR_VERSIONS: Final[frozenset[str]] = frozenset({"v1", "v2"})
ACCEPTED_PERSISTENCE_CODEC_VERSIONS: Final[frozenset[str]] = frozenset(
    {
        "v1",
        "v2",
        "v3",
        "v4",
        "v5",
        "v6",
        "v7",
        "v8",
        "v9",
        "v10",
        "v11",
        "v12",
        "v13",
        "v14",
        "v15",
        "v16",
        "v17",
        "v18",
        "v19",
        "v20",
        "v21",
        "v22",
        "v23",
        "v24",
        "v25",
        "v26",
        "v27",
    }
)

_SHA256_HEX_RE: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")
_HASH_PREFIX_LEN: Final[int] = 8

# Active non-legacy write pairs.  These are selected by
# ``checkpoint_schema_for_production`` when an optional V3/V4 channel is active;
# the run-create contract must accept the same exact pairs or a durable channel
# run cannot be bootstrapped.
_ACTIVE_WRITE_PAIRS: Final[frozenset[tuple[int, str]]] = frozenset(
    {
        (EVENT_SCHEMA_REPLAY_V22, "v20"),
        (EVENT_SCHEMA_REPLAY_V23, "v21"),
        (24, "v22"),
        (25, "v23"),
        (26, "v24"),
        (27, "v25"),
        (28, "v26"),
        (29, "v27"),
    }
)

__all__ = [
    "ACCEPTED_EVENT_SCHEMA_VERSIONS",
    "ACCEPTED_PERSISTENCE_CODEC_VERSIONS",
    "ACCEPTED_PROJECTOR_VERSIONS",
    "EVENT_SCHEMA_VERSION",
    "LEGACY_PENDING_FINALIZATION_CODEC_VERSION",
    "PENDING_FINALIZATION_CODEC_VERSION",
    "PENDING_FINALIZATION_CODEC_VERSION_V3",
    "PERSISTENCE_CODEC_VERSION",
    "PROJECTOR_VERSION",
    "BoundedTickJournalRepository",
    "BranchLineageRepository",
    "CommitHash",
    "DurableCommitAmbiguity",
    "DurableHead",
    "ExperimentId",
    "ExperimentMetadata",
    "ExperimentRepository",
    "ExperimentRunAssignment",
    "FinalizedBoundaryBatch",
    "PayloadHash",
    "PendingFinalizationRecord",
    "PendingFinalizationRepository",
    "PendingFinalizationStatus",
    "ReplayCommitPage",
    "ReplayEventPage",
    "ReplayFallbackPolicy",
    "ReplayMode",
    "ReplayRequest",
    "ReplayResult",
    "ReplayStatus",
    "RunControlRepository",
    "RunCreateRequest",
    "RunManifest",
    "RunnerAttemptStateRecord",
    "RunnerAttemptStateRepository",
    "ScientificEvidenceRepository",
    "SimulationRunRepository",
    "SnapshotId",
    "SnapshotRepository",
    "StreamRepository",
    "SubjectiveClonePort",
    "TickAppendRequest",
    "TickCommit",
    "TickJournalRepository",
    "VerifiedReplayBatch",
    "WorldEvent",
    "WorldRevision",
    "WorldSnapshot",
    "persistence_diagnostic_fields",
    "require_commit_hash",
    "require_payload_hash",
    "resolve_durable_head",
    "schema_projector_compatible",
]


class DurableCommitAmbiguity(RuntimeError):
    """Commit outcome is unknown; the durable writer must fence and reload.

    Raised when an append was dispatched but the driver did not positively
    report a server-side rejection. A rolled-back local transaction cannot
    prove the database did not commit, so callers fence instead of advancing
    or blindly retrying.
    """


def require_commit_hash(name: str, value: object) -> str:
    """Accept only lowercase SHA-256 hex digests (64 characters)."""
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a str")
    if _SHA256_HEX_RE.fullmatch(value) is None:
        raise ValueError(f"{name} must be 64 lowercase hexadecimal characters")
    return value


def require_payload_hash(name: str, value: object) -> str:
    """Accept only lowercase SHA-256 hex digests (64 characters)."""
    return require_commit_hash(name, value)


def _require_version_string(name: str, value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str")
    if not value:
        raise ValueError(f"{name} must be non-empty")
    return value


def _require_accepted_schema_version(name: str, value: object) -> int:
    version = require_exact_nonneg_int(name, value)
    if version not in ACCEPTED_EVENT_SCHEMA_VERSIONS:
        raise ValueError(
            f"{name} must be an accepted event schema version "
            f"({sorted(ACCEPTED_EVENT_SCHEMA_VERSIONS)})"
        )
    return version


def checkpoint_schema_for_production(
    *,
    production_active: bool,
    dynamics_active: bool = False,
    artifacts_active: bool = False,
    lifecycle_active: bool = False,
    new_agent_provenance_active: bool = False,
    kinship_active: bool = False,
    dependency_care_active: bool = False,
    durable_records_active: bool = False,
    knowledge_repositories_active: bool = False,
    bounded_experimentation_active: bool = False,
    possession_succession_active: bool = False,
    structured_commitments_active: bool = False,
    subjective_valuation_active: bool = False,
    resource_exchange_profile_active: bool = False,
    collective_projects_active: bool = False,
    public_goods_active: bool = False,
    regions_migration_active: bool = False,
    cultural_contact_active: bool = False,
    infrastructure_networks_active: bool = False,
    travel_network_active: bool = False,
    measurement_active: bool = False,
    disease_active: bool = False,
    ecological_feedback_active: bool = False,
    overexploitation_active: bool = False,
    disasters_active: bool = False,
) -> tuple[int, str]:
    """Choose the checkpoint schema for this run.

    Priority: disasters → ``(26, v24)``; else overexploitation → ``(29, v27)``;
    else ecology → ``(25, v23)``; else disease → ``(24, v22)``; else
    measurement → ``(28, v26)``; else travel → ``(27, v25)``; else
    infrastructure → ``(23, v21)``; … Schema numbers are not capability order.
    """
    if disasters_active:
        if not ecological_feedback_active:
            raise ValueError("disasters_requires_ecological_feedback")
        from simulation.versioning import (
            DISASTERS_WRITE_PAIR_CODEC,
            DISASTERS_WRITE_PAIR_EVENT,
        )

        pair = (
            DISASTERS_WRITE_PAIR_EVENT,
            DISASTERS_WRITE_PAIR_CODEC,
        )
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=disasters_active",
            pair[0],
            pair[1],
        )
        return pair
    if overexploitation_active:
        if not ecological_feedback_active:
            raise ValueError("overexploitation_requires_ecological_feedback")
        from simulation.versioning import (
            OVEREXPLOITATION_WRITE_PAIR_CODEC,
            OVEREXPLOITATION_WRITE_PAIR_EVENT,
        )

        pair = (
            OVEREXPLOITATION_WRITE_PAIR_EVENT,
            OVEREXPLOITATION_WRITE_PAIR_CODEC,
        )
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=overexploitation_active",
            pair[0],
            pair[1],
        )
        return pair
    if ecological_feedback_active:
        from simulation.versioning import (
            ECOLOGY_WRITE_PAIR_CODEC,
            ECOLOGY_WRITE_PAIR_EVENT,
        )

        pair = ECOLOGY_WRITE_PAIR_EVENT, ECOLOGY_WRITE_PAIR_CODEC
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=ecological_feedback_active",
            pair[0],
            pair[1],
        )
        return pair
    if disease_active:
        from simulation.versioning import (
            EPIDEMICS_WRITE_PAIR_CODEC,
            EPIDEMICS_WRITE_PAIR_EVENT,
        )

        pair = EPIDEMICS_WRITE_PAIR_EVENT, EPIDEMICS_WRITE_PAIR_CODEC
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=disease_active",
            pair[0],
            pair[1],
        )
        return pair
    if measurement_active:
        from simulation.versioning import (
            MEASUREMENT_WRITE_PAIR_CODEC,
            MEASUREMENT_WRITE_PAIR_EVENT,
        )

        pair = MEASUREMENT_WRITE_PAIR_EVENT, MEASUREMENT_WRITE_PAIR_CODEC
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=measurement_active",
            pair[0],
            pair[1],
        )
        return pair
    if travel_network_active:
        from simulation.versioning import (
            TRAVEL_NETWORK_WRITE_PAIR_CODEC,
            TRAVEL_NETWORK_WRITE_PAIR_EVENT,
        )

        pair = TRAVEL_NETWORK_WRITE_PAIR_EVENT, TRAVEL_NETWORK_WRITE_PAIR_CODEC
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=travel_network_active",
            pair[0],
            pair[1],
        )
        return pair
    if infrastructure_networks_active:
        pair = EVENT_SCHEMA_REPLAY_V23, "v21"
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=infrastructure_networks_active",
            pair[0],
            pair[1],
        )
        return pair
    if cultural_contact_active:
        pair = EVENT_SCHEMA_REPLAY_V22, "v20"
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=cultural_contact_active",
            pair[0],
            pair[1],
        )
        return pair
    if regions_migration_active:
        pair = EVENT_SCHEMA_REPLAY_V21, "v19"
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=regions_migration_active",
            pair[0],
            pair[1],
        )
        return pair
    if public_goods_active:
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=public_goods_active",
            EVENT_SCHEMA_REPLAY_V20,
            "v18",
        )
        pair = EVENT_SCHEMA_REPLAY_V20, "v18"
        return pair
    elif collective_projects_active:
        pair = EVENT_SCHEMA_REPLAY_V19, "v17"
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=collective_projects_active",
            pair[0],
            pair[1],
        )
        return pair
    if resource_exchange_profile_active:
        pair = EVENT_SCHEMA_REPLAY_V18, "v16"
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=resource_exchange_profile_active",
            pair[0],
            pair[1],
        )
        return pair
    if subjective_valuation_active:
        pair = EVENT_SCHEMA_REPLAY_V18, "v15"
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=subjective_valuation_active",
            pair[0],
            pair[1],
        )
    elif structured_commitments_active:
        pair = EVENT_SCHEMA_REPLAY_V17, "v14"
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=structured_commitments_active",
            pair[0],
            pair[1],
        )
    elif possession_succession_active:
        pair = EVENT_SCHEMA_REPLAY_V16, "v13"
        _LOG.info(
            "checkpoint_schema_selected schema_version=%s codec=%s "
            "reason=possession_succession_active",
            pair[0],
            pair[1],
        )
    elif bounded_experimentation_active:
        pair = EVENT_SCHEMA_REPLAY_V15, "v12"
    elif knowledge_repositories_active and durable_records_active:
        pair = EVENT_SCHEMA_REPLAY_V14, "v11"
    elif durable_records_active:
        pair = EVENT_SCHEMA_REPLAY_V13, "v10"
    elif dependency_care_active:
        pair = EVENT_SCHEMA_REPLAY_V12, "v9"
    elif kinship_active:
        pair = EVENT_SCHEMA_REPLAY_V11, "v8"
    elif new_agent_provenance_active:
        pair = EVENT_SCHEMA_REPLAY_V10, "v7"
    elif lifecycle_active:
        pair = EVENT_SCHEMA_REPLAY_V9, "v6"
    elif artifacts_active:
        pair = EVENT_SCHEMA_REPLAY_V8, "v5"
    elif dynamics_active:
        pair = EVENT_SCHEMA_REPLAY_V7, "v4"
    elif production_active:
        pair = EVENT_SCHEMA_REPLAY_V6, "v3"
    else:
        pair = EVENT_SCHEMA_VERSION, PERSISTENCE_CODEC_VERSION
    _LOG.debug(
        "checkpoint_schema_selected event_schema=%s codec=%s "
        "knowledge_repositories_active=%s durable_records_active=%s "
        "dependency_care_active=%s kinship_active=%s "
        "new_agent_provenance_active=%s lifecycle_active=%s artifacts_active=%s",
        pair[0],
        pair[1],
        knowledge_repositories_active,
        durable_records_active,
        dependency_care_active,
        kinship_active,
        new_agent_provenance_active,
        lifecycle_active,
        artifacts_active,
    )
    return pair


def _require_write_schema_version(name: str, value: object) -> int:
    version = require_exact_nonneg_int(name, value)
    if version != EVENT_SCHEMA_VERSION:
        raise ValueError(
            f"{name} must equal EVENT_SCHEMA_VERSION ({EVENT_SCHEMA_VERSION})"
        )
    return version


def _require_accepted_projector_version(name: str, value: object) -> str:
    version = _require_version_string(name, value)
    if version not in ACCEPTED_PROJECTOR_VERSIONS:
        raise ValueError(
            f"{name} must be an accepted projector version "
            f"({sorted(ACCEPTED_PROJECTOR_VERSIONS)})"
        )
    return version


def _require_write_projector_version(name: str, value: object) -> str:
    version = _require_version_string(name, value)
    if version != PROJECTOR_VERSION:
        raise ValueError(f"{name} must equal PROJECTOR_VERSION ({PROJECTOR_VERSION})")
    return version


def _require_accepted_persistence_codec_version(name: str, value: object) -> str:
    version = _require_version_string(name, value)
    if version not in ACCEPTED_PERSISTENCE_CODEC_VERSIONS:
        raise ValueError(
            f"{name} must be an accepted persistence codec version "
            f"({sorted(ACCEPTED_PERSISTENCE_CODEC_VERSIONS)})"
        )
    return version


def _require_write_persistence_codec_version(name: str, value: object) -> str:
    version = _require_version_string(name, value)
    if version != PERSISTENCE_CODEC_VERSION:
        raise ValueError(
            f"{name} must equal PERSISTENCE_CODEC_VERSION ({PERSISTENCE_CODEC_VERSION})"
        )
    return version


def schema_projector_compatible(
    *, event_schema_version: int, projector_version: str
) -> bool:
    """True when schema and projector pair without mixed-version dispatch."""
    if event_schema_version == EVENT_SCHEMA_REPLAY_V2:
        return projector_version == "v1"
    if event_schema_version in {
        EVENT_SCHEMA_REPLAY_V3,
        EVENT_SCHEMA_REPLAY_V4,
        EVENT_SCHEMA_REPLAY_V5,
        EVENT_SCHEMA_REPLAY_V6,
        EVENT_SCHEMA_REPLAY_V7,
        EVENT_SCHEMA_REPLAY_V8,
        EVENT_SCHEMA_REPLAY_V9,
        EVENT_SCHEMA_REPLAY_V10,
        EVENT_SCHEMA_REPLAY_V11,
        EVENT_SCHEMA_REPLAY_V12,
        EVENT_SCHEMA_REPLAY_V13,
        EVENT_SCHEMA_REPLAY_V14,
        EVENT_SCHEMA_REPLAY_V15,
        EVENT_SCHEMA_REPLAY_V16,
        EVENT_SCHEMA_REPLAY_V17,
        EVENT_SCHEMA_REPLAY_V18,
        EVENT_SCHEMA_REPLAY_V19,
        EVENT_SCHEMA_REPLAY_V20,
        EVENT_SCHEMA_REPLAY_V21,
        EVENT_SCHEMA_REPLAY_V22,
        EVENT_SCHEMA_REPLAY_V23,
        EVENT_SCHEMA_REPLAY_V26,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V26,
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        return projector_version == "v2"
    return False


@dataclass(frozen=True, slots=True)
class ExperimentId:
    """Stable experiment identity."""

    value: str

    def __post_init__(self) -> None:
        require_stable_id("ExperimentId.value", self.value)


@dataclass(frozen=True, slots=True)
class SnapshotId:
    """Stable immutable checkpoint identity."""

    value: str

    def __post_init__(self) -> None:
        require_stable_id("SnapshotId.value", self.value)


@dataclass(frozen=True, slots=True)
class CommitHash:
    """Chained per-run commit digest (SHA-256 hex)."""

    value: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "value", require_commit_hash("CommitHash.value", self.value)
        )


@dataclass(frozen=True, slots=True)
class PayloadHash:
    """Canonical payload digest (SHA-256 hex)."""

    value: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "value", require_payload_hash("PayloadHash.value", self.value)
        )


@dataclass(frozen=True, slots=True)
class RunManifest:
    """Immutable identity and version envelope for one durable simulation run."""

    run_id: RunId
    world_id: WorldId
    seed: int
    config: SimulationRunConfig
    derivation_version: str
    event_schema_version: int
    projector_version: str
    persistence_codec_version: str

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("RunManifest.run_id must be RunId")
        if type(self.world_id) is not WorldId:
            raise TypeError("RunManifest.world_id must be WorldId")
        object.__setattr__(self, "seed", require_seed(self.seed))
        if type(self.config) is not SimulationRunConfig:
            raise TypeError("RunManifest.config must be SimulationRunConfig")
        if self.config.seed != self.seed:
            raise ValueError("RunManifest.seed must match config.seed")
        object.__setattr__(
            self,
            "derivation_version",
            _require_version_string(
                "RunManifest.derivation_version", self.derivation_version
            ),
        )
        object.__setattr__(
            self,
            "event_schema_version",
            _require_accepted_schema_version(
                "RunManifest.event_schema_version", self.event_schema_version
            ),
        )
        object.__setattr__(
            self,
            "projector_version",
            _require_accepted_projector_version(
                "RunManifest.projector_version", self.projector_version
            ),
        )
        object.__setattr__(
            self,
            "persistence_codec_version",
            _require_accepted_persistence_codec_version(
                "RunManifest.persistence_codec_version",
                self.persistence_codec_version,
            ),
        )
        if not schema_projector_compatible(
            event_schema_version=self.event_schema_version,
            projector_version=self.projector_version,
        ):
            raise ValueError(
                "RunManifest event schema and projector versions are incompatible"
            )


def _copy_production_rows[T](values: object, model_type: type[T]) -> tuple[T, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise TypeError(f"{model_type.__name__} collection must be a sequence")
    copied: list[T] = []
    for value in values:
        if type(value) is not model_type:
            raise TypeError(f"entries must be {model_type.__name__}")
        copied.append(value)
    return tuple(copied)


def _copy_hazard_rows(values: object) -> tuple[ActiveHazard, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise TypeError("active_hazards collection must be a sequence")
    copied: list[ActiveHazard] = []
    for value in values:
        if type(value) is not ActiveHazard:
            raise TypeError("entries must be ActiveHazard")
        copied.append(value)
    return tuple(copied)


def _copy_artifact_rows(values: object) -> tuple[InformationArtifact, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise TypeError("artifacts collection must be a sequence")
    copied: list[InformationArtifact] = []
    for value in values:
        if type(value) is not InformationArtifact:
            raise TypeError("entries must be InformationArtifact")
        copied.append(value)
    return tuple(copied)


@dataclass(frozen=True, slots=True)
class WorldSnapshot:
    """Immutable objective checkpoint. Contains no live World or session token."""

    snapshot_id: SnapshotId
    run_id: RunId
    world_id: WorldId
    seed: int
    config: SimulationRunConfig
    registrations: Sequence[AgentRegistration]
    locations: Sequence[Location]
    bodies: Sequence[AgentBody]
    items: Sequence[Item]
    resources: Sequence[Resource]
    weather: Sequence[Weather]
    next_tick: Tick
    revision: WorldRevision
    event_schema_version: int
    projector_version: str
    persistence_codec_version: str
    derivation_version: str
    integrity_hash: PayloadHash
    predecessor_commit_hash: CommitHash | None
    structures: Sequence[Structure] = ()
    production_jobs: Sequence[ProductionJob] = ()
    tool_marks: Sequence[ToolMark] = ()
    active_hazards: Sequence[ActiveHazard] = ()
    artifacts: Sequence[InformationArtifact] = ()
    lifecycle_records: Sequence[object] = ()
    kinship_edges: Sequence[object] = ()
    dependency_need_registers: Sequence[object] = ()
    repositories: Sequence[KnowledgeRepository] = ()
    corpse_custody_item_ids: Sequence[EntityId] = ()
    exchange_offers: Sequence[ExchangeOffer] = ()
    collective_projects: Sequence[CollectiveProject] = ()
    regions_migration: RegionsMigrationSpec | None = None
    journeys: Sequence[Journey] | None = None
    infrastructure: Sequence[InfrastructureAsset] | None = None
    travel_network: Sequence[RouteCondition] | None = None
    instrument_states: Sequence[InstrumentState] = ()
    measurement_references: Sequence[MeasurementReference] = ()
    disease_mechanics: DiseaseCheckpointSection | None = None
    ecological_resources: EcologicalResourcesCheckpointSection | None = None
    environmental_dynamics: EnvironmentalDynamicsSpec | None = None
    disaster_state: DisasterStateSection | None = None

    @staticmethod
    def _measurement_rows(
        name: str, values: object, model_type: type
    ) -> tuple[Any, ...]:
        if isinstance(values, (str, bytes, Mapping)) or not isinstance(
            values, Sequence
        ):
            raise TypeError(f"{name} must be an ordered sequence")
        rows = tuple(values)
        if any(type(item) is not model_type for item in rows):
            raise TypeError(f"{name} entries must be {model_type.__name__}")
        ids = [row.item_id.value for row in rows]
        if ids != sorted(ids) or len(set(ids)) != len(ids):
            raise ValueError(f"{name} must be uniquely ordered by item id")
        return rows

    def __post_init__(self) -> None:
        if type(self.snapshot_id) is not SnapshotId:
            raise TypeError("WorldSnapshot.snapshot_id must be SnapshotId")
        if type(self.run_id) is not RunId:
            raise TypeError("WorldSnapshot.run_id must be RunId")
        if type(self.world_id) is not WorldId:
            raise TypeError("WorldSnapshot.world_id must be WorldId")
        object.__setattr__(self, "seed", require_seed(self.seed))
        if type(self.config) is not SimulationRunConfig:
            raise TypeError("WorldSnapshot.config must be SimulationRunConfig")
        if self.config.seed != self.seed:
            raise ValueError("WorldSnapshot.seed must match config.seed")
        if type(self.next_tick) is not Tick:
            raise TypeError("WorldSnapshot.next_tick must be Tick")
        if type(self.revision) is not WorldRevision:
            raise TypeError("WorldSnapshot.revision must be WorldRevision")
        object.__setattr__(
            self,
            "event_schema_version",
            _require_accepted_schema_version(
                "WorldSnapshot.event_schema_version", self.event_schema_version
            ),
        )
        object.__setattr__(
            self,
            "projector_version",
            _require_accepted_projector_version(
                "WorldSnapshot.projector_version", self.projector_version
            ),
        )
        object.__setattr__(
            self,
            "persistence_codec_version",
            _require_accepted_persistence_codec_version(
                "WorldSnapshot.persistence_codec_version",
                self.persistence_codec_version,
            ),
        )
        if not schema_projector_compatible(
            event_schema_version=self.event_schema_version,
            projector_version=self.projector_version,
        ):
            raise ValueError(
                "WorldSnapshot event schema and projector versions are incompatible"
            )
        object.__setattr__(
            self,
            "derivation_version",
            _require_version_string(
                "WorldSnapshot.derivation_version", self.derivation_version
            ),
        )
        if type(self.integrity_hash) is not PayloadHash:
            raise TypeError("WorldSnapshot.integrity_hash must be PayloadHash")
        if (
            self.predecessor_commit_hash is not None
            and type(self.predecessor_commit_hash) is not CommitHash
        ):
            raise TypeError(
                "WorldSnapshot.predecessor_commit_hash must be CommitHash or None"
            )
        if (
            self.regions_migration is not None
            and type(self.regions_migration) is not RegionsMigrationSpec
        ):
            raise TypeError("regions_migration must be RegionsMigrationSpec or None")
        journey_rows: tuple[Journey, ...] | None
        if self.journeys is None and self.regions_migration is None:
            journey_rows = None
        else:
            raw_journeys = () if self.journeys is None else self.journeys
            if isinstance(raw_journeys, (str, bytes, Mapping)) or not isinstance(
                raw_journeys, Sequence
            ):
                raise TypeError("journeys must be an ordered sequence")
            journey_rows = tuple(raw_journeys)
            if any(type(item) is not Journey for item in journey_rows):
                raise TypeError("journeys entries must be Journey")
        if self.persistence_codec_version in {"v21", "v25"}:
            expected_schema = (
                EVENT_SCHEMA_REPLAY_V23
                if self.persistence_codec_version == "v21"
                else EVENT_SCHEMA_REPLAY_V27
            )
            if self.event_schema_version != expected_schema:
                raise ValueError(
                    f"codec {self.persistence_codec_version} requires event schema "
                    f"{expected_schema}"
                )
            if (self.regions_migration is None) != (journey_rows is None):
                raise ValueError(
                    f"codec {self.persistence_codec_version} regions_migration and "
                    "journeys must both be set or both absent"
                )
        elif self.persistence_codec_version in {"v19", "v20"}:
            expected = (
                EVENT_SCHEMA_REPLAY_V21
                if self.persistence_codec_version == "v19"
                else EVENT_SCHEMA_REPLAY_V22
            )
            if self.event_schema_version != expected:
                raise ValueError(
                    f"codec {self.persistence_codec_version} requires event schema "
                    f"{expected}"
                )
            if self.regions_migration is None or journey_rows is None:
                raise ValueError(
                    f"codec {self.persistence_codec_version} requires regions_migration"
                )
        elif self.persistence_codec_version in {"v22", "v23", "v26", "v27"}:
            if (self.regions_migration is None) != (journey_rows is None):
                raise ValueError(
                    f"codec {self.persistence_codec_version} regions_migration and "
                    "journeys must both be set or both absent"
                )
        elif self.regions_migration is not None or journey_rows is not None:
            raise ValueError("regional migration checkpoint fields require codec v19")
        object.__setattr__(self, "journeys", journey_rows)
        infra_rows: tuple[InfrastructureAsset, ...] | None
        if self.infrastructure is None:
            infra_rows = None
        else:
            if isinstance(self.infrastructure, (str, bytes, Mapping)) or not isinstance(
                self.infrastructure, Sequence
            ):
                raise TypeError("infrastructure must be an ordered sequence or None")
            infra_rows = tuple(self.infrastructure)
            if any(type(item) is not InfrastructureAsset for item in infra_rows):
                raise TypeError("infrastructure entries must be InfrastructureAsset")
        if self.persistence_codec_version in {"v21", "v25", "v26", "v27"}:
            if infra_rows is None:
                raise ValueError(
                    f"codec {self.persistence_codec_version} requires "
                    "infrastructure channel rows"
                )
        elif self.persistence_codec_version in {"v22", "v23", "v24"}:
            # v24 may carry infrastructure when disasters compose with the channel.
            pass
        elif infra_rows is not None:
            raise ValueError("infrastructure checkpoint fields require codec v21")
        object.__setattr__(self, "infrastructure", infra_rows)
        route_rows: tuple[RouteCondition, ...] | None
        if self.travel_network is None:
            route_rows = None
        else:
            if isinstance(self.travel_network, (str, bytes, Mapping)) or not isinstance(
                self.travel_network, Sequence
            ):
                raise TypeError("travel_network must be an ordered sequence or None")
            from world.travel_network import (
                MAX_ROUTE_CONDITIONS,
                require_route_conditions,
            )

            route_rows = require_route_conditions(
                self.travel_network, max_items=MAX_ROUTE_CONDITIONS
            )
            if any(type(item) is not RouteCondition for item in route_rows):
                raise TypeError("travel_network entries must be RouteCondition")
        if self.persistence_codec_version in {"v25", "v26"}:
            if route_rows is None:
                raise ValueError("travel_network_checkpoint_fields_require_codec_v25")
            if (
                self.persistence_codec_version == "v25"
                and self.regions_migration is None
            ):
                raise ValueError("travel_network_checkpoint_requires_regions")
        elif self.persistence_codec_version in {"v22", "v23", "v24", "v27"}:
            pass
        elif route_rows is not None:
            raise ValueError("travel_network_checkpoint_fields_require_codec_v25")
        if route_rows is not None:
            if route_rows != tuple(
                sorted(route_rows, key=lambda row: row.edge_key)
            ):
                raise ValueError("travel_network_checkpoint_invalid_rows")
            adjacency = {
                location.entity_id: set(location.adjacent)
                for location in self.locations
            }
            seen_edges: set[tuple[str, str]] = set()
            for row in route_rows:
                if row.edge_key in seen_edges:
                    raise ValueError("travel_network_checkpoint_invalid_rows")
                seen_edges.add(row.edge_key)
                if row.destination_id not in adjacency.get(row.origin_id, set()):
                    raise ValueError("travel_network_checkpoint_invalid_rows")
        object.__setattr__(self, "travel_network", route_rows)
        instrument_rows = self._measurement_rows(
            "instrument_states", self.instrument_states, InstrumentState
        )
        reference_rows = self._measurement_rows(
            "measurement_references",
            self.measurement_references,
            MeasurementReference,
        )
        if self.persistence_codec_version == "v26":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V28:
                raise ValueError("codec v26 requires event schema 28")
        elif self.persistence_codec_version in {"v22", "v23", "v27"}:
            pass
        elif instrument_rows or reference_rows:
            raise ValueError(
                "measurement checkpoint fields require codec v26"
            )
        object.__setattr__(self, "instrument_states", instrument_rows)
        object.__setattr__(self, "measurement_references", reference_rows)
        if self.persistence_codec_version == "v22":
            from simulation.disease_checkpoint import DiseaseCheckpointSection
            from simulation.versioning import (
                EPIDEMICS_WRITE_PAIR_EVENT,
            )

            if self.event_schema_version != EPIDEMICS_WRITE_PAIR_EVENT:
                raise ValueError("codec v22 requires event schema 24")
            if type(self.disease_mechanics) is not DiseaseCheckpointSection:
                raise TypeError(
                    "codec v22 requires DiseaseCheckpointSection disease_mechanics"
                )
        elif self.persistence_codec_version == "v23":
            from simulation.ecological_resources_checkpoint import (
                EcologicalResourcesCheckpointSection,
            )
            from simulation.versioning import ECOLOGY_WRITE_PAIR_EVENT

            if self.event_schema_version != ECOLOGY_WRITE_PAIR_EVENT:
                raise ValueError("codec v23 requires event schema 25")
            if (
                type(self.ecological_resources)
                is not EcologicalResourcesCheckpointSection
            ):
                raise TypeError(
                    "codec v23 requires EcologicalResourcesCheckpointSection"
                )
            if type(self.environmental_dynamics) is not EnvironmentalDynamicsSpec:
                raise TypeError("codec v23 requires EnvironmentalDynamicsSpec")
            if self.disease_mechanics is not None:
                from simulation.disease_checkpoint import DiseaseCheckpointSection

                if type(self.disease_mechanics) is not DiseaseCheckpointSection:
                    raise TypeError(
                        "v23 disease_mechanics must be DiseaseCheckpointSection"
                    )
        elif self.persistence_codec_version == "v27":
            from simulation.ecological_resources_checkpoint import (
                EcologicalResourcesCheckpointSection,
            )
            from simulation.versioning import (
                OVEREXPLOITATION_WRITE_PAIR_EVENT,
            )

            if self.event_schema_version != OVEREXPLOITATION_WRITE_PAIR_EVENT:
                raise ValueError("codec v27 requires event schema 29")
            if self.projector_version != "v2":
                raise ValueError("codec v27 requires projector v2")
            if (
                type(self.ecological_resources)
                is not EcologicalResourcesCheckpointSection
            ):
                raise TypeError(
                    "codec v27 requires EcologicalResourcesCheckpointSection"
                )
            if type(self.environmental_dynamics) is not EnvironmentalDynamicsSpec:
                raise TypeError("codec v27 requires EnvironmentalDynamicsSpec")
            if infra_rows is None:
                raise ValueError("codec v27 requires infrastructure channel rows")
            if self.disease_mechanics is not None:
                from simulation.disease_checkpoint import DiseaseCheckpointSection

                if type(self.disease_mechanics) is not DiseaseCheckpointSection:
                    raise TypeError(
                        "v27 disease_mechanics must be DiseaseCheckpointSection"
                    )
            if self.disaster_state is not None:
                raise ValueError("disaster_state requires codec v24")
        elif self.persistence_codec_version == "v24":
            from simulation.disasters_checkpoint import DisasterStateSection
            from simulation.ecological_resources_checkpoint import (
                EcologicalResourcesCheckpointSection,
            )
            from simulation.versioning import (
                DISASTERS_WRITE_PAIR_EVENT,
            )

            if self.event_schema_version != DISASTERS_WRITE_PAIR_EVENT:
                raise ValueError("codec v24 requires event schema 26")
            if self.projector_version != "v2":
                raise ValueError("codec v24 requires projector v2")
            if (
                type(self.ecological_resources)
                is not EcologicalResourcesCheckpointSection
            ):
                raise TypeError(
                    "codec v24 requires EcologicalResourcesCheckpointSection"
                )
            if type(self.environmental_dynamics) is not EnvironmentalDynamicsSpec:
                raise TypeError("codec v24 requires EnvironmentalDynamicsSpec")
            if type(self.disaster_state) is not DisasterStateSection:
                raise TypeError("codec v24 requires DisasterStateSection")
            if self.disease_mechanics is not None:
                from simulation.disease_checkpoint import DiseaseCheckpointSection

                if type(self.disease_mechanics) is not DiseaseCheckpointSection:
                    raise TypeError(
                        "v24 disease_mechanics must be DiseaseCheckpointSection"
                    )
        elif self.disease_mechanics is not None:
            raise ValueError("disease_mechanics checkpoint requires codec v22")
        elif self.ecological_resources is not None:
            raise ValueError(
                "ecological_resources checkpoint requires codec v23, v24, or v27"
            )
        elif self.environmental_dynamics is not None:
            raise ValueError(
                "environmental_dynamics checkpoint requires codec v23, v24, or v27"
            )
        elif self.disaster_state is not None:
            raise ValueError("disaster_state requires codec v24")
        # Reuse bootstrap graph validation and ordered copying (inventory order
        # is preserved inside AgentBody).
        ecology_bootstrap = None
        ecology_digest = None
        if self.persistence_codec_version in {"v23", "v24", "v27"}:
            assert self.ecological_resources is not None
            from simulation.bootstrap import (
                _ecological_digest_from_snapshot,
                _ecological_resources_from_snapshot,
            )

            ecology_bootstrap = _ecological_resources_from_snapshot(self)
            ecology_digest = _ecological_digest_from_snapshot(self)
        bootstrap = WorldBootstrap(
            world_id=self.world_id,
            revision=self.revision,
            locations=self.locations,
            items=self.items,
            resources=self.resources,
            bodies=self.bodies,
            weather=self.weather,
            registrations=self.registrations,
            artifacts=self.artifacts,
            repositories=self.repositories,
            instrument_states=instrument_rows,
            measurement_references=reference_rows,
            regions_migration=self.regions_migration,
            journeys=journey_rows,
            ecological_resources=ecology_bootstrap,
            ecological_policy_digest=ecology_digest,
        )
        bootstrap.validate_finalized_boundary(max(0, self.next_tick.value - 1))
        object.__setattr__(self, "locations", bootstrap.locations)
        object.__setattr__(self, "items", bootstrap.items)
        object.__setattr__(self, "resources", bootstrap.resources)
        object.__setattr__(self, "bodies", bootstrap.bodies)
        object.__setattr__(self, "weather", bootstrap.weather)
        object.__setattr__(self, "registrations", bootstrap.registrations)
        object.__setattr__(self, "artifacts", bootstrap.artifacts)
        object.__setattr__(self, "repositories", bootstrap.repositories)
        object.__setattr__(
            self, "instrument_states", bootstrap.instrument_states
        )
        object.__setattr__(
            self, "measurement_references", bootstrap.measurement_references
        )
        object.__setattr__(
            self,
            "journeys",
            None
            if bootstrap.journeys is None
            else tuple(
                sorted(bootstrap.journeys, key=lambda journey: journey.journey_id)
            ),
        )
        object.__setattr__(
            self, "structures", _copy_production_rows(self.structures, Structure)
        )
        object.__setattr__(
            self,
            "production_jobs",
            _copy_production_rows(self.production_jobs, ProductionJob),
        )
        object.__setattr__(
            self, "tool_marks", _copy_production_rows(self.tool_marks, ToolMark)
        )
        object.__setattr__(
            self, "active_hazards", _copy_hazard_rows(self.active_hazards)
        )
        if self.persistence_codec_version == "v3":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V6:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v3_requires_schema_6"
                )
                raise ValueError("codec v3 requires event schema 6")
        elif self.persistence_codec_version == "v4":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V7:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v4_requires_schema_7"
                )
                raise ValueError("codec v4 requires event schema 7")
        elif self.persistence_codec_version == "v5":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V8:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v5_requires_schema_8"
                )
                raise ValueError("codec v5 requires event schema 8")
        elif self.persistence_codec_version == "v6":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V9:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v6_requires_schema_9"
                )
                raise ValueError("codec v6 requires event schema 9")
        elif self.persistence_codec_version == "v7":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V10:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v7_requires_schema_10"
                )
                raise ValueError("codec v7 requires event schema 10")
        elif self.persistence_codec_version == "v8":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V11:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v8_requires_schema_11"
                )
                raise ValueError("codec v8 requires event schema 11")
        elif self.persistence_codec_version == "v9":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V12:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v9_requires_schema_12"
                )
                raise ValueError("codec v9 requires event schema 12")
        elif self.persistence_codec_version == "v10":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V13:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v10_requires_schema_13"
                )
                raise ValueError("codec v10 requires event schema 13")
        elif self.persistence_codec_version == "v11":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V14:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v11_requires_schema_14"
                )
                raise ValueError("codec v11 requires event schema 14")
        elif self.persistence_codec_version == "v12":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V15:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v12_requires_schema_15"
                )
                raise ValueError("codec v12 requires event schema 15")
        elif self.persistence_codec_version == "v13":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V16:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v13_requires_schema_16"
                )
                raise ValueError("codec v13 requires event schema 16")
        elif self.persistence_codec_version == "v15":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V18:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v15_requires_schema_18"
                )
                raise ValueError("codec v15 requires event schema 18")
        elif self.persistence_codec_version == "v16":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V18:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v16_requires_schema_18"
                )
                raise ValueError("codec v16 requires event schema 18")
        elif self.persistence_codec_version == "v18":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V20:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v18_requires_schema_20"
                )
                raise ValueError("codec v18 requires event schema 20")
        elif self.persistence_codec_version == "v19":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V21:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v19_requires_schema_21"
                )
                raise ValueError("codec v19 requires event schema 21")
        elif self.persistence_codec_version == "v20":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V22:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v20_requires_schema_22"
                )
                raise ValueError("codec v20 requires event schema 22")
        elif self.persistence_codec_version == "v21":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V23:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v21_requires_schema_23"
                )
                raise ValueError("codec v21 requires event schema 23")
        elif self.persistence_codec_version == "v25":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V27:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v25_requires_schema_27"
                )
                raise ValueError("codec v25 requires event schema 27")
        elif self.persistence_codec_version == "v17":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V19:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v17_requires_schema_19"
                )
                raise ValueError("codec v17 requires event schema 19")
        elif self.persistence_codec_version == "v14":
            if self.event_schema_version != EVENT_SCHEMA_REPLAY_V17:
                _LOG.error(
                    "codec_schema_mismatch reason_code=codec_v14_requires_schema_17"
                )
                raise ValueError("codec v14 requires event schema 17")
        elif self.structures or self.production_jobs or self.tool_marks:
            raise ValueError("production checkpoint fields require codec v3")
        if (
            self.persistence_codec_version
            not in {
                "v4",
                "v5",
                "v6",
                "v7",
                "v8",
                "v9",
                "v10",
                "v11",
                "v12",
                "v13",
                "v14",
                "v15",
                "v16",
                "v17",
                "v18",
                "v19",
                "v20",
                "v21",
                "v22",
                "v23",
                "v25",
                "v26",
                "v27",
            }
            and self.active_hazards
        ):
            raise ValueError("active_hazards require codec v4")
        if (
            self.persistence_codec_version
            not in {
                "v5",
                "v6",
                "v7",
                "v8",
                "v9",
                "v10",
                "v11",
                "v12",
                "v13",
                "v14",
                "v15",
                "v16",
                "v17",
                "v18",
                "v19",
                "v20",
                "v21",
                "v22",
                "v23",
                "v25",
                "v26",
                "v27",
            }
            and self.artifacts
        ):
            _LOG.error("codec_schema_mismatch reason_code=artifacts_require_codec_v5")
            raise ValueError("artifacts require codec v5")
        from world.lifecycle import AgentLifecycleRecord

        records: list[AgentLifecycleRecord] = []
        for raw in self.lifecycle_records:
            if type(raw) is not AgentLifecycleRecord:
                raise TypeError(
                    "lifecycle_records entries must be AgentLifecycleRecord"
                )
            records.append(raw)
        object.__setattr__(self, "lifecycle_records", tuple(records))
        if (
            self.persistence_codec_version
            not in {
                "v6",
                "v7",
                "v8",
                "v9",
                "v10",
                "v11",
                "v12",
                "v13",
                "v14",
                "v15",
                "v16",
                "v17",
                "v18",
                "v19",
                "v20",
                "v21",
                "v22",
                "v23",
                "v25",
                "v26",
                "v27",
            }
            and records
        ):
            _LOG.error(
                "codec_schema_mismatch reason_code=lifecycle_records_require_codec_v6"
            )
            raise ValueError("lifecycle_records require codec v6, v7, v8, v9, or v10")
        from world.kinship import KinshipEdge

        kinship_rows: list[KinshipEdge] = []
        for raw in self.kinship_edges:
            if type(raw) is not KinshipEdge:
                raise TypeError("kinship_edges entries must be KinshipEdge")
            kinship_rows.append(raw)
        object.__setattr__(self, "kinship_edges", tuple(kinship_rows))
        if (
            self.persistence_codec_version
            not in {
                "v8",
                "v9",
                "v10",
                "v11",
                "v12",
                "v13",
                "v14",
                "v15",
                "v16",
                "v17",
                "v18",
                "v19",
                "v20",
                "v21",
                "v22",
                "v23",
                "v25",
                "v26",
                "v27",
            }
            and kinship_rows
        ):
            _LOG.error(
                "codec_schema_mismatch reason_code=kinship_edges_require_codec_v8"
            )
            raise ValueError("kinship_edges require codec v8, v9, or v10")
        from world.dependency_care import DependencyNeedRegister

        need_rows: list[DependencyNeedRegister] = []
        for raw in self.dependency_need_registers:
            if type(raw) is not DependencyNeedRegister:
                raise TypeError(
                    "dependency_need_registers entries must be DependencyNeedRegister"
                )
            need_rows.append(raw)
        object.__setattr__(self, "dependency_need_registers", tuple(need_rows))
        if (
            self.persistence_codec_version
            not in {
                "v9",
                "v10",
                "v11",
                "v12",
                "v13",
                "v14",
                "v15",
                "v16",
                "v17",
                "v18",
                "v19",
                "v20",
                "v21",
                "v22",
                "v23",
                "v25",
                "v26",
                "v27",
            }
            and need_rows
        ):
            _LOG.error(
                "codec_schema_mismatch "
                "reason_code=dependency_need_registers_require_codec_v9"
            )
            raise ValueError("dependency_need_registers require codec v9, v10, or v11")
        repo_rows: list[KnowledgeRepository] = []
        for raw in self.repositories:
            if type(raw) is not KnowledgeRepository:
                raise TypeError("repositories entries must be KnowledgeRepository")
            repo_rows.append(raw)
        object.__setattr__(self, "repositories", tuple(repo_rows))
        if (
            self.persistence_codec_version
            not in {
                "v11",
                "v12",
                "v13",
                "v14",
                "v15",
                "v16",
                "v17",
                "v18",
                "v19",
                "v20",
                "v21",
                "v22",
                "v23",
                "v25",
                "v26",
                "v27",
            }
            and repo_rows
        ):
            _LOG.error(
                "codec_schema_mismatch reason_code=repositories_require_codec_v11"
            )
            raise ValueError("repositories require codec v11")
        custody_ids: list[EntityId] = []
        for raw in self.corpse_custody_item_ids:
            if type(raw) is not EntityId:
                raise TypeError("corpse_custody_item_ids entries must be EntityId")
            custody_ids.append(raw)
        if len(custody_ids) != len(set(custody_ids)):
            raise ValueError("corpse_custody_item_ids must be unique")
        object.__setattr__(self, "corpse_custody_item_ids", tuple(custody_ids))
        if (
            self.persistence_codec_version
            not in {
                "v13",
                "v14",
                "v15",
                "v16",
                "v17",
                "v18",
                "v19",
                "v20",
                "v21",
                "v22",
                "v23",
                "v25",
                "v26",
                "v27",
            }
            and custody_ids
        ):
            _LOG.error(
                "codec_schema_mismatch reason_code=corpse_custody_requires_codec_v13"
            )
            raise ValueError("corpse_custody_item_ids require codec v13")
        from world.subjective_value import ExchangeOffer

        offer_rows: list[ExchangeOffer] = []
        for raw in self.exchange_offers:
            if type(raw) is not ExchangeOffer:
                raise TypeError("exchange_offers entries must be ExchangeOffer")
            offer_rows.append(raw)
        object.__setattr__(self, "exchange_offers", tuple(offer_rows))
        if (
            self.persistence_codec_version
            not in {
                "v15",
                "v16",
                "v17",
                "v18",
                "v19",
                "v20",
                "v21",
                "v22",
                "v23",
                "v25",
                "v26",
                "v27",
            }
            and offer_rows
        ):
            _LOG.error(
                "codec_schema_mismatch reason_code=exchange_offers_require_codec_v15"
            )
            raise ValueError("exchange_offers require codec v15")
        from world.collective_projects import CollectiveProject
        from world.production import StructureKind

        project_rows: list[CollectiveProject] = []
        for raw in self.collective_projects:
            if type(raw) is not CollectiveProject:
                raise TypeError("collective_projects entries must be CollectiveProject")
            project_rows.append(raw)
        object.__setattr__(self, "collective_projects", tuple(project_rows))
        _collective_codecs = {
            "v17",
            "v18",
            "v19",
            "v20",
            "v21",
            "v22",
            "v23",
            "v25",
            "v26",
            "v27",
        }
        if self.persistence_codec_version not in _collective_codecs and project_rows:
            _LOG.warning(
                "collective_projects present on pre-v17 payload codec=%s "
                "project_count=%s",
                self.persistence_codec_version,
                len(project_rows),
            )
            raise ValueError("collective_projects require codec v17")
        if self.persistence_codec_version not in {
            "v17",
            "v18",
            "v19",
            "v20",
            "v21",
            "v22",
            "v23",
            "v25",
            "v26",
            "v27",
        }:
            for structure in self.structures:
                if structure.kind in {StructureKind.BRIDGE, StructureKind.RECORD_SITE}:
                    _LOG.warning(
                        "structure kind rejected on pre-v17 payload codec=%s kind=%s",
                        self.persistence_codec_version,
                        structure.kind.value,
                    )
                    raise ValueError("bridge and record_site require codec v17")
        if self.persistence_codec_version not in {
            "v18",
            "v19",
            "v20",
            "v21",
            "v22",
            "v23",
            "v25",
            "v26",
            "v27",
        }:
            for structure in self.structures:
                if structure.kind in {StructureKind.WELL, StructureKind.WARNING_POST}:
                    _LOG.warning(
                        "structure kind rejected on pre-v18 payload codec=%s kind=%s",
                        self.persistence_codec_version,
                        structure.kind.value,
                    )
                    raise ValueError("well and warning_post require codec v18")

        _infra_structure_codecs = {
            "v21",
            "v22",
            "v23",
            "v25",
            "v26",
            "v27",
        }
        if self.persistence_codec_version not in _infra_structure_codecs:
            for structure in self.structures:
                if structure.kind in {
                    StructureKind.ROAD,
                    StructureKind.IRRIGATION,
                    StructureKind.TRADE_POST,
                }:
                    _LOG.warning(
                        "structure kind rejected on pre-v21 payload codec=%s kind=%s",
                        self.persistence_codec_version,
                        structure.kind.value,
                    )
                    raise ValueError("road irrigation trade_post require codec v21")
        if self.persistence_codec_version in {
            "v6",
            "v7",
            "v8",
            "v9",
            "v10",
            "v11",
            "v12",
            "v13",
            "v14",
            "v15",
            "v16",
            "v17",
            "v18",
            "v19",
            "v20",
            "v21",
            "v22",
            "v23",
            "v25",
            "v26",
            "v27",
        }:
            custody_count = sum(
                1
                for artifact in self.artifacts
                if artifact.custodian_repository_id is not None
            )
            _LOG.debug(
                "lifecycle_snapshot_codec codec_version=%s lifecycle_record_count=%s "
                "kinship_edge_count=%s dependency_need_register_count=%s "
                "repository_count=%s custody_count=%s",
                self.persistence_codec_version,
                len(records),
                len(kinship_rows),
                len(need_rows),
                len(repo_rows),
                custody_count,
            )


@dataclass(frozen=True, slots=True)
class ExperimentMetadata:
    """Queryable experiment label. Values must not appear in diagnostic logs."""

    experiment_id: ExperimentId
    label: str

    def __post_init__(self) -> None:
        if type(self.experiment_id) is not ExperimentId:
            raise TypeError("ExperimentMetadata.experiment_id must be ExperimentId")
        object.__setattr__(
            self,
            "label",
            require_bounded_text(
                "ExperimentMetadata.label", self.label, max_length=256
            ),
        )


@dataclass(frozen=True, slots=True)
class ExperimentRunAssignment:
    """Immutable binding of one run into an experiment."""

    experiment_id: ExperimentId
    run_id: RunId
    ordinal: int = 0

    def __post_init__(self) -> None:
        if type(self.experiment_id) is not ExperimentId:
            raise TypeError(
                "ExperimentRunAssignment.experiment_id must be ExperimentId"
            )
        if type(self.run_id) is not RunId:
            raise TypeError("ExperimentRunAssignment.run_id must be RunId")
        object.__setattr__(
            self,
            "ordinal",
            require_exact_nonneg_int("ExperimentRunAssignment.ordinal", self.ordinal),
        )


@dataclass(frozen=True, slots=True)
class RunCreateRequest:
    """Atomic create input: manifest fields, bootstrap checkpoint, assignment."""

    run_id: RunId
    world_id: WorldId
    seed: int
    config: SimulationRunConfig
    bootstrap: WorldSnapshot
    derivation_version: str = DERIVATION_VERSION
    event_schema_version: int = EVENT_SCHEMA_VERSION
    projector_version: str = PROJECTOR_VERSION
    persistence_codec_version: str = PERSISTENCE_CODEC_VERSION
    experiment_assignment: ExperimentRunAssignment | None = None

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("RunCreateRequest.run_id must be RunId")
        if type(self.world_id) is not WorldId:
            raise TypeError("RunCreateRequest.world_id must be WorldId")
        object.__setattr__(self, "seed", require_seed(self.seed))
        if type(self.config) is not SimulationRunConfig:
            raise TypeError("RunCreateRequest.config must be SimulationRunConfig")
        if self.config.seed != self.seed:
            raise ValueError("RunCreateRequest.seed must match config.seed")
        if type(self.bootstrap) is not WorldSnapshot:
            raise TypeError("RunCreateRequest.bootstrap must be WorldSnapshot")
        if self.bootstrap.run_id != self.run_id:
            raise ValueError("RunCreateRequest.bootstrap.run_id must match run_id")
        if self.bootstrap.world_id != self.world_id:
            raise ValueError("RunCreateRequest.bootstrap.world_id must match world_id")
        if self.bootstrap.seed != self.seed:
            raise ValueError("RunCreateRequest.bootstrap.seed must match seed")
        if self.bootstrap.config != self.config:
            raise ValueError("RunCreateRequest.bootstrap.config must match config")
        if self.bootstrap.next_tick != Tick(0):
            raise ValueError("RunCreateRequest.bootstrap.next_tick must be Tick(0)")
        if self.bootstrap.predecessor_commit_hash is not None:
            raise ValueError(
                "RunCreateRequest.bootstrap.predecessor_commit_hash must be None"
            )
        object.__setattr__(
            self,
            "derivation_version",
            _require_version_string(
                "RunCreateRequest.derivation_version", self.derivation_version
            ),
        )
        regions_migration_checkpoint = self.event_schema_version in {
            EVENT_SCHEMA_REPLAY_V21,
            EVENT_SCHEMA_REPLAY_V22,
            EVENT_SCHEMA_REPLAY_V23,
        } and self.persistence_codec_version in {"v19", "v20", "v21", "v25"}
        production_checkpoint = (
            self.event_schema_version == EVENT_SCHEMA_REPLAY_V6
            and self.persistence_codec_version == "v3"
        )
        dynamics_checkpoint = (
            self.event_schema_version == EVENT_SCHEMA_REPLAY_V7
            and self.persistence_codec_version == "v4"
        )
        artifacts_checkpoint = (
            self.event_schema_version == EVENT_SCHEMA_REPLAY_V8
            and self.persistence_codec_version == "v5"
        )
        lifecycle_checkpoint = (
            self.event_schema_version == EVENT_SCHEMA_REPLAY_V9
            and self.persistence_codec_version == "v6"
        )
        new_agent_checkpoint = (
            self.event_schema_version == EVENT_SCHEMA_REPLAY_V10
            and self.persistence_codec_version == "v7"
        )
        active_write_pair = (
            self.event_schema_version,
            self.persistence_codec_version,
        ) in _ACTIVE_WRITE_PAIRS
        object.__setattr__(
            self,
            "event_schema_version",
            (
                EVENT_SCHEMA_REPLAY_V21
                if regions_migration_checkpoint
                else EVENT_SCHEMA_REPLAY_V10
                if new_agent_checkpoint
                else EVENT_SCHEMA_REPLAY_V9
                if lifecycle_checkpoint
                else EVENT_SCHEMA_REPLAY_V8
                if artifacts_checkpoint
                else EVENT_SCHEMA_REPLAY_V7
                if dynamics_checkpoint
                else EVENT_SCHEMA_REPLAY_V6
                if production_checkpoint
                else self.event_schema_version
                if active_write_pair
                else _require_write_schema_version(
                    "RunCreateRequest.event_schema_version", self.event_schema_version
                )
            ),
        )
        object.__setattr__(
            self,
            "projector_version",
            _require_write_projector_version(
                "RunCreateRequest.projector_version", self.projector_version
            ),
        )
        object.__setattr__(
            self,
            "persistence_codec_version",
            (
                (
                    "v20"
                    if self.event_schema_version == EVENT_SCHEMA_REPLAY_V22
                    else "v19"
                )
                if regions_migration_checkpoint
                else "v7"
                if new_agent_checkpoint
                else "v6"
                if lifecycle_checkpoint
                else "v5"
                if artifacts_checkpoint
                else "v4"
                if dynamics_checkpoint
                else "v3"
                if production_checkpoint
                else self.persistence_codec_version
                if active_write_pair
                else _require_write_persistence_codec_version(
                    "RunCreateRequest.persistence_codec_version",
                    self.persistence_codec_version,
                )
            ),
        )
        if self.bootstrap.derivation_version != self.derivation_version:
            raise ValueError("bootstrap.derivation_version must match request")
        if self.bootstrap.event_schema_version != self.event_schema_version:
            raise ValueError("bootstrap.event_schema_version must match request")
        if self.bootstrap.projector_version != self.projector_version:
            raise ValueError("bootstrap.projector_version must match request")
        if self.bootstrap.persistence_codec_version != self.persistence_codec_version:
            raise ValueError("bootstrap.persistence_codec_version must match request")
        if self.experiment_assignment is not None:
            if type(self.experiment_assignment) is not ExperimentRunAssignment:
                raise TypeError(
                    "RunCreateRequest.experiment_assignment must be "
                    "ExperimentRunAssignment or None"
                )
            if self.experiment_assignment.run_id != self.run_id:
                raise ValueError(
                    "RunCreateRequest.experiment_assignment.run_id must match run_id"
                )


@dataclass(frozen=True, slots=True)
class TickCommit:
    """Cursor and integrity metadata for one atomically appended tick."""

    run_id: RunId
    tick: Tick
    resulting_tick: Tick
    base_revision: WorldRevision
    resulting_revision: WorldRevision
    predecessor_commit_hash: CommitHash | None
    commit_hash: CommitHash
    idempotency_key: str
    event_count: int
    payload_hash: PayloadHash
    snapshot_id: SnapshotId | None = None
    scheduler_decision: SchedulerTickDecision | None = None

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("TickCommit.run_id must be RunId")
        if type(self.tick) is not Tick:
            raise TypeError("TickCommit.tick must be Tick")
        if type(self.resulting_tick) is not Tick:
            raise TypeError("TickCommit.resulting_tick must be Tick")
        if self.resulting_tick.value != self.tick.value + 1:
            raise ValueError("TickCommit.resulting_tick must be exactly tick + 1")
        if type(self.base_revision) is not WorldRevision:
            raise TypeError("TickCommit.base_revision must be WorldRevision")
        if type(self.resulting_revision) is not WorldRevision:
            raise TypeError("TickCommit.resulting_revision must be WorldRevision")
        if self.resulting_revision.value < self.base_revision.value:
            raise ValueError("TickCommit.resulting_revision must be >= base_revision")
        if (
            self.predecessor_commit_hash is not None
            and type(self.predecessor_commit_hash) is not CommitHash
        ):
            raise TypeError(
                "TickCommit.predecessor_commit_hash must be CommitHash or None"
            )
        if type(self.commit_hash) is not CommitHash:
            raise TypeError("TickCommit.commit_hash must be CommitHash")
        object.__setattr__(
            self,
            "idempotency_key",
            require_stable_id("TickCommit.idempotency_key", self.idempotency_key),
        )
        object.__setattr__(
            self,
            "event_count",
            require_exact_nonneg_int("TickCommit.event_count", self.event_count),
        )
        if type(self.payload_hash) is not PayloadHash:
            raise TypeError("TickCommit.payload_hash must be PayloadHash")
        if self.snapshot_id is not None and type(self.snapshot_id) is not SnapshotId:
            raise TypeError("TickCommit.snapshot_id must be SnapshotId or None")
        if (
            self.scheduler_decision is not None
            and type(self.scheduler_decision) is not SchedulerTickDecision
        ):
            raise TypeError(
                "TickCommit.scheduler_decision must be SchedulerTickDecision or None"
            )
        if (
            self.scheduler_decision is not None
            and self.scheduler_decision.tick != self.tick.value
        ):
            raise ValueError(
                "TickCommit.scheduler_decision tick must match commit tick"
            )


@dataclass(frozen=True, slots=True)
class TickAppendRequest:
    """Atomic tick append input with optimistic predecessor checks."""

    run_id: RunId
    tick: Tick
    expected_base_revision: WorldRevision
    expected_predecessor_commit_hash: CommitHash | None
    idempotency_key: str
    events: Sequence[WorldEvent] = field(default_factory=tuple)
    snapshot: WorldSnapshot | None = None
    scheduler_decision: SchedulerTickDecision | None = None

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("TickAppendRequest.run_id must be RunId")
        if type(self.tick) is not Tick:
            raise TypeError("TickAppendRequest.tick must be Tick")
        if type(self.expected_base_revision) is not WorldRevision:
            raise TypeError(
                "TickAppendRequest.expected_base_revision must be WorldRevision"
            )
        if (
            self.expected_predecessor_commit_hash is not None
            and type(self.expected_predecessor_commit_hash) is not CommitHash
        ):
            raise TypeError(
                "TickAppendRequest.expected_predecessor_commit_hash must be "
                "CommitHash or None"
            )
        object.__setattr__(
            self,
            "idempotency_key",
            require_stable_id(
                "TickAppendRequest.idempotency_key", self.idempotency_key
            ),
        )
        object.__setattr__(
            self, "events", _copy_events("TickAppendRequest.events", self.events)
        )
        for event in self.events:
            if event.run_id != self.run_id.value:
                raise ValueError(
                    "TickAppendRequest.events run_id must match request run_id"
                )
            if event.tick != self.tick.value:
                raise ValueError(
                    "TickAppendRequest.events tick must match request tick"
                )
        if self.snapshot is not None:
            if type(self.snapshot) is not WorldSnapshot:
                raise TypeError(
                    "TickAppendRequest.snapshot must be WorldSnapshot or None"
                )
            if self.snapshot.run_id != self.run_id:
                raise ValueError("TickAppendRequest.snapshot.run_id must match")
            if self.snapshot.next_tick.value != self.tick.value + 1:
                raise ValueError(
                    "TickAppendRequest.snapshot.next_tick must equal tick + 1"
                )
            # Checkpoint predecessor is this tick's commit hash (chain cursor
            # after the producing tick), not the tick write's expected
            # predecessor. The durable service/repository verifies equality
            # against the computed commit hash.
            if self.snapshot.predecessor_commit_hash is None:
                raise ValueError(
                    "TickAppendRequest.snapshot.predecessor_commit_hash must "
                    "equal this tick's commit hash"
                )
        if (
            self.scheduler_decision is not None
            and type(self.scheduler_decision) is not SchedulerTickDecision
        ):
            raise TypeError(
                "TickAppendRequest.scheduler_decision must be "
                "SchedulerTickDecision or None"
            )
        if (
            self.scheduler_decision is not None
            and self.scheduler_decision.tick != self.tick.value
        ):
            raise ValueError(
                "TickAppendRequest.scheduler_decision tick must match request tick"
            )


class ReplayFallbackPolicy(StrEnum):
    """Checkpoint selection policy for reconstruction."""

    LATEST_AT_OR_BEFORE = "latest_at_or_before"
    REQUIRE_EXACT = "require_exact"


class ReplayMode(StrEnum):
    """Whether a successful replay may continue appending to the same run."""

    CONTINUATION = "continuation"
    READONLY = "readonly"


class ReplayStatus(StrEnum):
    """Closed result status without embedding a live engine."""

    OK = "ok"
    SNAPSHOT_MISSING = "snapshot_missing"
    VERSION_INCOMPATIBLE = "version_incompatible"
    STREAM_DISCONTINUITY = "stream_discontinuity"
    TARGET_UNREACHABLE = "target_unreachable"


@dataclass(frozen=True, slots=True)
class ReplayRequest:
    """Public replay input. Engine materialization is owned by ReplayService."""

    run_id: RunId
    target_tick: Tick | None
    fallback_policy: ReplayFallbackPolicy = ReplayFallbackPolicy.LATEST_AT_OR_BEFORE
    skill_policy: object | None = None
    skill_entity_ids: Sequence[object] | None = None
    skill_ledger: object | None = None
    skill_untargeted_request_ids: frozenset[str] | None = None
    teaching_policy: object | None = None
    teaching_entity_ids: Sequence[object] | None = None
    teaching_offers: object | None = None
    production_catalog: object | None = None
    environmental_dynamics: object | None = None
    population_lifecycle: object | None = None
    new_agent_initialization: object | None = None
    kinship_spec: object | None = None
    disease_mechanics: DiseaseMechanicsSpec | None = None
    ecological_resources: object | None = None
    disasters: object | None = None

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("ReplayRequest.run_id must be RunId")
        if self.target_tick is not None and type(self.target_tick) is not Tick:
            raise TypeError("ReplayRequest.target_tick must be Tick or None")
        if type(self.fallback_policy) is not ReplayFallbackPolicy:
            raise TypeError(
                "ReplayRequest.fallback_policy must be ReplayFallbackPolicy"
            )
        if self.disease_mechanics is not None:
            from simulation.disease_config import DiseaseMechanicsSpec

            if type(self.disease_mechanics) is not DiseaseMechanicsSpec:
                raise TypeError(
                    "ReplayRequest.disease_mechanics must be DiseaseMechanicsSpec "
                    "or None"
                )
        if self.ecological_resources is not None:
            from simulation.ecological_resources_config import EcologicalResourcesSpec

            if type(self.ecological_resources) is not EcologicalResourcesSpec:
                raise TypeError(
                    "ReplayRequest.ecological_resources must be "
                    "EcologicalResourcesSpec or None"
                )
        if self.disasters is not None:
            from simulation.disasters_config import DisastersSpec

            if type(self.disasters) is not DisastersSpec:
                raise TypeError(
                    "ReplayRequest.disasters must be DisastersSpec or None"
                )


@dataclass(frozen=True, slots=True)
class ReplayResult:
    """Detached replay outcome metadata. No live WorldEngine is included."""

    run_id: RunId
    status: ReplayStatus
    mode: ReplayMode
    snapshot_id: SnapshotId | None
    snapshot_next_tick: Tick | None
    target_tick: Tick | None
    events_applied: int
    event_schema_version: int
    projector_version: str
    persistence_codec_version: str

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("ReplayResult.run_id must be RunId")
        if type(self.status) is not ReplayStatus:
            raise TypeError("ReplayResult.status must be ReplayStatus")
        if type(self.mode) is not ReplayMode:
            raise TypeError("ReplayResult.mode must be ReplayMode")
        if self.snapshot_id is not None and type(self.snapshot_id) is not SnapshotId:
            raise TypeError("ReplayResult.snapshot_id must be SnapshotId or None")
        if (
            self.snapshot_next_tick is not None
            and type(self.snapshot_next_tick) is not Tick
        ):
            raise TypeError("ReplayResult.snapshot_next_tick must be Tick or None")
        if self.target_tick is not None and type(self.target_tick) is not Tick:
            raise TypeError("ReplayResult.target_tick must be Tick or None")
        object.__setattr__(
            self,
            "events_applied",
            require_exact_nonneg_int(
                "ReplayResult.events_applied", self.events_applied
            ),
        )
        object.__setattr__(
            self,
            "event_schema_version",
            require_exact_nonneg_int(
                "ReplayResult.event_schema_version", self.event_schema_version
            ),
        )
        object.__setattr__(
            self,
            "projector_version",
            _require_version_string(
                "ReplayResult.projector_version", self.projector_version
            ),
        )
        object.__setattr__(
            self,
            "persistence_codec_version",
            _require_version_string(
                "ReplayResult.persistence_codec_version",
                self.persistence_codec_version,
            ),
        )


class SimulationRunRepository(Protocol):
    """Create and load immutable run manifests."""

    async def create_run(self, request: RunCreateRequest) -> RunManifest: ...

    async def get_run(self, run_id: RunId) -> RunManifest | None: ...


class TickJournalRepository(Protocol):
    """Append-only tick commits and ordered event reads."""

    async def append_tick(self, request: TickAppendRequest) -> TickCommit: ...

    async def get_tick_commit(self, run_id: RunId, tick: Tick) -> TickCommit | None: ...

    async def list_events(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        to_tick: Tick | None,
        limit: int,
        offset: int,
    ) -> tuple[WorldEvent, ...]: ...

    async def list_tick_commits(
        self,
        run_id: RunId,
        *,
        from_tick: Tick,
        to_tick: Tick | None,
    ) -> tuple[TickCommit, ...]: ...


@dataclass(frozen=True, slots=True)
class ReplayEventPage:
    """Detached page of objective events for inspection without a live engine."""

    run_id: RunId
    from_tick: Tick
    to_tick: Tick | None
    limit: int
    offset: int
    events: tuple[WorldEvent, ...]
    next_offset: int | None

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("ReplayEventPage.run_id must be RunId")
        if type(self.from_tick) is not Tick:
            raise TypeError("ReplayEventPage.from_tick must be Tick")
        if self.to_tick is not None and type(self.to_tick) is not Tick:
            raise TypeError("ReplayEventPage.to_tick must be Tick or None")
        object.__setattr__(
            self,
            "limit",
            require_exact_nonneg_int("ReplayEventPage.limit", self.limit),
        )
        object.__setattr__(
            self,
            "offset",
            require_exact_nonneg_int("ReplayEventPage.offset", self.offset),
        )
        if isinstance(self.events, (set, frozenset)):
            raise TypeError("events must be ordered")
        events = tuple(self.events)
        for item in events:
            if type(item) is not WorldEvent:
                raise TypeError("events entries must be WorldEvent")
        object.__setattr__(self, "events", events)
        if self.next_offset is not None:
            object.__setattr__(
                self,
                "next_offset",
                require_exact_nonneg_int(
                    "ReplayEventPage.next_offset", self.next_offset
                ),
            )


@dataclass(frozen=True, slots=True)
class ReplayCommitPage:
    """Detached page of tick commits for inspection without a live engine."""

    run_id: RunId
    from_tick: Tick
    to_tick: Tick | None
    commits: tuple[TickCommit, ...]
    next_from_tick: Tick | None

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("ReplayCommitPage.run_id must be RunId")
        if type(self.from_tick) is not Tick:
            raise TypeError("ReplayCommitPage.from_tick must be Tick")
        if self.to_tick is not None and type(self.to_tick) is not Tick:
            raise TypeError("ReplayCommitPage.to_tick must be Tick or None")
        if isinstance(self.commits, (set, frozenset)):
            raise TypeError("commits must be ordered")
        commits = tuple(self.commits)
        for item in commits:
            if type(item) is not TickCommit:
                raise TypeError("commits entries must be TickCommit")
        object.__setattr__(self, "commits", commits)
        if self.next_from_tick is not None and type(self.next_from_tick) is not Tick:
            raise TypeError("next_from_tick must be Tick or None")


@dataclass(frozen=True, slots=True)
class DurableHead:
    """Detached verified durable run head; no retained engine or cache."""

    run_id: RunId
    next_tick: Tick
    revision: WorldRevision
    last_commit_hash: CommitHash | None
    latest_event_tick: Tick | None
    latest_event_sequence: int | None
    event_schema_version: int
    projector_version: str
    persistence_codec_version: str

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("DurableHead.run_id must be RunId")
        if type(self.next_tick) is not Tick:
            raise TypeError("DurableHead.next_tick must be Tick")
        if type(self.revision) is not WorldRevision:
            raise TypeError("DurableHead.revision must be WorldRevision")
        if (
            self.last_commit_hash is not None
            and type(self.last_commit_hash) is not CommitHash
        ):
            raise TypeError("DurableHead.last_commit_hash must be CommitHash or None")
        if (
            self.latest_event_tick is not None
            and type(self.latest_event_tick) is not Tick
        ):
            raise TypeError("DurableHead.latest_event_tick must be Tick or None")
        if self.latest_event_sequence is not None:
            object.__setattr__(
                self,
                "latest_event_sequence",
                require_exact_nonneg_int(
                    "DurableHead.latest_event_sequence", self.latest_event_sequence
                ),
            )
        if (self.latest_event_tick is None) != (self.latest_event_sequence is None):
            raise ValueError(
                "DurableHead latest event tick and sequence must both be set or None"
            )
        object.__setattr__(
            self,
            "event_schema_version",
            require_exact_nonneg_int(
                "DurableHead.event_schema_version", self.event_schema_version
            ),
        )
        object.__setattr__(
            self,
            "projector_version",
            _require_version_string(
                "DurableHead.projector_version", self.projector_version
            ),
        )
        object.__setattr__(
            self,
            "persistence_codec_version",
            _require_version_string(
                "DurableHead.persistence_codec_version",
                self.persistence_codec_version,
            ),
        )


@dataclass(frozen=True, slots=True)
class VerifiedReplayBatch:
    """One fully authenticated tick batch consumed by engine-owned restore.

    A batch is emitted only after its commit payload, commit hash and chain
    cursor have been verified. ``tick_complete`` is explicit so a caller can
    distinguish an eventless tick from an interrupted stream.
    """

    run_id: RunId
    tick: Tick
    commit: TickCommit
    events: tuple[WorldEvent, ...]
    tick_complete: bool

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("VerifiedReplayBatch.run_id must be RunId")
        if type(self.tick) is not Tick:
            raise TypeError("VerifiedReplayBatch.tick must be Tick")
        if type(self.commit) is not TickCommit:
            raise TypeError("VerifiedReplayBatch.commit must be TickCommit")
        if self.commit.tick != self.tick:
            raise ValueError("VerifiedReplayBatch commit tick must match tick")
        if isinstance(self.events, (set, frozenset)):
            raise TypeError("events must be ordered")
        events = tuple(self.events)
        for item in events:
            if type(item) is not WorldEvent:
                raise TypeError("events entries must be WorldEvent")
            if item.tick != self.tick.value:
                raise ValueError("events must belong to the batch tick")
        if len(events) != self.commit.event_count:
            raise ValueError("events must match commit event_count")
        object.__setattr__(self, "events", events)
        if type(self.tick_complete) is not bool:
            raise TypeError("VerifiedReplayBatch.tick_complete must be bool")


class BoundedTickJournalRepository(Protocol):
    """Extended bounded journal reads; legacy repositories remain valid."""

    async def get_latest_tick_commit(
        self, run_id: RunId, *, through_tick: Tick | None = None
    ) -> TickCommit | None: ...

    async def list_tick_commits_keyset(
        self,
        run_id: RunId,
        *,
        after_tick: Tick,
        through_tick: Tick | None,
        limit: int,
    ) -> tuple[TickCommit, ...]: ...

    async def get_event_by_id(
        self,
        run_id: RunId,
        event_id: str,
        *,
        through_tick: Tick | None = None,
    ) -> WorldEvent | None: ...

    async def get_latest_event(
        self, run_id: RunId, *, through_tick: Tick | None = None
    ) -> WorldEvent | None: ...


async def resolve_durable_head(
    runs: SimulationRunRepository,
    journal: TickJournalRepository,
    run_id: RunId,
    *,
    through_tick: Tick | None = None,
) -> DurableHead:
    """Resolve one detached verified head from bounded repository reads."""
    if type(run_id) is not RunId:
        raise TypeError("run_id must be RunId")
    if through_tick is not None and type(through_tick) is not Tick:
        raise TypeError("through_tick must be Tick or None")
    manifest = await runs.get_run(run_id)
    if manifest is None:
        raise ValueError("durable_head_run_not_found")
    latest_commit: TickCommit | None
    latest_event: WorldEvent | None
    if hasattr(journal, "get_latest_tick_commit"):
        latest_commit = await journal.get_latest_tick_commit(
            run_id, through_tick=through_tick
        )
    else:
        commits = await journal.list_tick_commits(
            run_id, from_tick=Tick(0), to_tick=through_tick
        )
        latest_commit = commits[-1] if commits else None
    if hasattr(journal, "get_latest_event"):
        latest_event = await journal.get_latest_event(run_id, through_tick=through_tick)
    else:
        latest_event = None
    if latest_commit is None:
        return DurableHead(
            run_id=run_id,
            next_tick=Tick(0),
            revision=WorldRevision(0),
            last_commit_hash=None,
            latest_event_tick=None,
            latest_event_sequence=None,
            event_schema_version=manifest.event_schema_version,
            projector_version=manifest.projector_version,
            persistence_codec_version=manifest.persistence_codec_version,
        )
    return DurableHead(
        run_id=run_id,
        next_tick=Tick(latest_commit.tick.value + 1),
        revision=latest_commit.resulting_revision,
        last_commit_hash=latest_commit.commit_hash,
        latest_event_tick=(None if latest_event is None else Tick(latest_event.tick)),
        latest_event_sequence=(None if latest_event is None else latest_event.sequence),
        event_schema_version=manifest.event_schema_version,
        projector_version=manifest.projector_version,
        persistence_codec_version=manifest.persistence_codec_version,
    )


class SnapshotRepository(Protocol):
    """Immutable checkpoint lookup."""

    async def get_latest_at_or_before(
        self, run_id: RunId, tick: Tick
    ) -> WorldSnapshot | None: ...

    async def get_snapshot(self, snapshot_id: SnapshotId) -> WorldSnapshot | None: ...


class ExperimentRepository(Protocol):
    """Experiment metadata and run assignment ports."""

    async def create_experiment(
        self, metadata: ExperimentMetadata
    ) -> ExperimentMetadata: ...

    async def assign_run(
        self, assignment: ExperimentRunAssignment
    ) -> ExperimentRunAssignment: ...

    async def get_experiment(
        self, experiment_id: ExperimentId
    ) -> ExperimentMetadata | None: ...


class PendingFinalizationStatus(StrEnum):
    """Outbox status for one pending subjective finalization."""

    PENDING = "pending"
    FINALIZED = "finalized"
    ABORTED = "aborted"


PENDING_FINALIZATION_CODEC_VERSION: Final[str] = "finalization-command-v1"
PENDING_FINALIZATION_CODEC_VERSION_V2: Final[str] = "finalization-command-v2"
PENDING_FINALIZATION_CODEC_VERSION_V3: Final[str] = "finalization-command-v3"
PENDING_FINALIZATION_CODEC_VERSION_V4: Final[str] = "finalization-command-v4"
PENDING_FINALIZATION_CODEC_VERSION_V5: Final[str] = "finalization-command-v5"
PENDING_FINALIZATION_CODEC_VERSION_V6: Final[str] = "finalization-command-v6"
PENDING_FINALIZATION_CODEC_VERSION_V7: Final[str] = "finalization-command-v7"
PENDING_FINALIZATION_ACCEPTED_VERSIONS: Final[frozenset[str]] = frozenset(
    {
        PENDING_FINALIZATION_CODEC_VERSION,
        PENDING_FINALIZATION_CODEC_VERSION_V2,
        PENDING_FINALIZATION_CODEC_VERSION_V3,
        PENDING_FINALIZATION_CODEC_VERSION_V4,
        PENDING_FINALIZATION_CODEC_VERSION_V5,
        PENDING_FINALIZATION_CODEC_VERSION_V6,
        PENDING_FINALIZATION_CODEC_VERSION_V7,
    }
)
LEGACY_PENDING_FINALIZATION_CODEC_VERSION: Final[str] = "pending-finalization-v1"


@dataclass(frozen=True, slots=True)
class PendingFinalizationRecord:
    """Append-only pending finalization outbox row (not objective authority)."""

    run_id: RunId
    agent_id: str
    tick: int
    invocation_id: str
    integrity_hash: str
    codec_version: str
    payload: Mapping[str, object]
    status: PendingFinalizationStatus

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        require_stable_id("agent_id", self.agent_id)
        object.__setattr__(self, "tick", require_exact_nonneg_int("tick", self.tick))
        require_stable_id("invocation_id", self.invocation_id)
        require_stable_id("integrity_hash", self.integrity_hash)
        require_stable_id("codec_version", self.codec_version)
        if type(self.status) is not PendingFinalizationStatus:
            raise TypeError("status must be PendingFinalizationStatus")
        if isinstance(self.payload, (str, bytes)) or not isinstance(
            self.payload, Mapping
        ):
            raise TypeError("payload must be a mapping")
        object.__setattr__(self, "payload", dict(self.payload))


@dataclass(frozen=True, slots=True)
class RunnerAttemptStateRecord:
    """Append-only runner attempt recovery state."""

    run_id: RunId
    attempt_id: str
    tick: int
    phase: str
    recovery_required: bool
    integrity_hash: str
    codec_version: str
    payload: Mapping[str, object]

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        require_stable_id("attempt_id", self.attempt_id)
        object.__setattr__(self, "tick", require_exact_nonneg_int("tick", self.tick))
        require_stable_id("phase", self.phase)
        if type(self.recovery_required) is not bool:
            raise TypeError("recovery_required must be bool")
        require_stable_id("integrity_hash", self.integrity_hash)
        require_stable_id("codec_version", self.codec_version)
        if isinstance(self.payload, (str, bytes)) or not isinstance(
            self.payload, Mapping
        ):
            raise TypeError("payload must be a mapping")
        object.__setattr__(self, "payload", dict(self.payload))


class PendingFinalizationRepository(Protocol):
    """Append-only pending subjective finalization outbox."""

    async def append_pending(self, record: PendingFinalizationRecord) -> None: ...

    async def mark_finalized(
        self, *, run_id: RunId, agent_id: str, invocation_id: str
    ) -> None: ...

    async def mark_aborted(
        self, *, run_id: RunId, agent_id: str, invocation_id: str
    ) -> None: ...

    async def list_pending_for_tick(
        self, *, run_id: RunId, tick: int
    ) -> tuple[PendingFinalizationRecord, ...]: ...

    async def list_pending_for_run(
        self, *, run_id: RunId
    ) -> tuple[PendingFinalizationRecord, ...]: ...


class RunnerAttemptStateRepository(Protocol):
    """Append-only runner attempt recovery records."""

    async def append_attempt(self, record: RunnerAttemptStateRecord) -> None: ...

    async def list_recovery_required(
        self, *, run_id: RunId
    ) -> tuple[RunnerAttemptStateRecord, ...]: ...


class RunControlRepository(Protocol):
    """Durable run-control head: config V2, lifecycle, leases, progress."""

    async def upsert_configured(
        self,
        record: RunControlRecord,
    ) -> RunControlRecord: ...

    async def get(self, run_id: RunId) -> RunControlRecord | None: ...

    async def replace_configuration(
        self,
        record: RunControlRecord,
        *,
        expected_version: int,
    ) -> RunControlRecord: ...

    async def transition(
        self,
        *,
        run_id: RunId,
        expected_version: int,
        to_state: RunLifecycleState,
        reason_code: str,
        operation_id: str,
        ticks_committed: int | None = None,
        progress_cursor: int | None = None,
        terminal_reason_code: str | None = None,
    ) -> RunControlRecord: ...

    async def claim_lease(
        self,
        *,
        run_id: RunId,
        expected_version: int,
        lease: ExecutionLease,
        operation_id: str,
    ) -> RunControlRecord: ...

    async def heartbeat_lease(
        self,
        *,
        run_id: RunId,
        lease_id: str,
        heartbeat_at_unix_ms: int,
        expires_at_unix_ms: int,
        operation_id: str,
    ) -> RunControlRecord: ...

    async def release_lease(
        self,
        *,
        run_id: RunId,
        lease_id: str,
        operation_id: str,
    ) -> RunControlRecord: ...

    async def list_transitions(
        self, *, run_id: RunId
    ) -> tuple[RunLifecycleTransition, ...]: ...

    async def list_runs(
        self,
        *,
        after_run_id: str | None = None,
        limit: int = 100,
    ) -> tuple[RunControlRecord, ...]: ...


@dataclass(frozen=True, slots=True)
class FinalizedBoundaryBatch:
    """Atomic evidence + stream publication at a finalized tick boundary."""

    run_id: RunId
    tick: int
    resolutions: tuple[ActionResolutionRecord, ...] = ()
    goal_revisions: tuple[GoalRevisionRecord, ...] = ()
    stream_drafts: tuple[StreamRecordDraft, ...] = ()
    manifest: EvidenceManifest | None = None

    def __post_init__(self) -> None:
        if type(self.run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        object.__setattr__(
            self,
            "tick",
            require_exact_nonneg_int("tick", self.tick),
        )
        object.__setattr__(self, "resolutions", tuple(self.resolutions))
        object.__setattr__(self, "goal_revisions", tuple(self.goal_revisions))
        object.__setattr__(self, "stream_drafts", tuple(self.stream_drafts))
        for resolution in self.resolutions:
            if type(resolution) is not ActionResolutionRecord:
                raise TypeError("resolutions must be ActionResolutionRecord")
            if resolution.run_id != self.run_id.value:
                raise ValueError("resolution_run_mismatch")
        for goal in self.goal_revisions:
            if type(goal) is not GoalRevisionRecord:
                raise TypeError("goal_revisions must be GoalRevisionRecord")
            if goal.run_id != self.run_id.value:
                raise ValueError("goal_run_mismatch")
        for draft in self.stream_drafts:
            if type(draft) is not StreamRecordDraft:
                raise TypeError("stream_drafts must be StreamRecordDraft")
        if self.manifest is not None:
            if type(self.manifest) is not EvidenceManifest:
                raise TypeError("manifest must be EvidenceManifest")
            if self.manifest.run_id != self.run_id.value:
                raise ValueError("manifest_run_mismatch")


class ScientificEvidenceRepository(Protocol):
    """Append-only goal revisions, action resolutions, and evidence manifests."""

    async def append_goal_revision(self, record: GoalRevisionRecord) -> None: ...

    async def append_action_resolution(
        self, record: ActionResolutionRecord
    ) -> None: ...

    async def append_manifest(self, manifest: EvidenceManifest) -> None: ...

    async def get_manifest(
        self, *, run_id: str, manifest_hash: str | None = None
    ) -> EvidenceManifest | None: ...

    async def list_goal_revisions(
        self, *, run_id: str
    ) -> tuple[GoalRevisionRecord, ...]: ...

    async def list_action_resolutions(
        self, *, run_id: str, tick: int | None = None
    ) -> tuple[ActionResolutionRecord, ...]: ...

    async def publish_finalized_boundary(
        self, batch: FinalizedBoundaryBatch
    ) -> tuple[StreamRecord, ...]: ...


class StreamRepository(Protocol):
    """Unified durable stream/outbox with one monotonic cursor per run."""

    async def publish(
        self, *, run_id: RunId, drafts: Sequence[StreamRecordDraft]
    ) -> tuple[StreamRecord, ...]: ...

    async def read_after(
        self, *, run_id: RunId, after_cursor: int, limit: int
    ) -> tuple[StreamRecord, ...]: ...

    async def high_water(self, *, run_id: RunId) -> int: ...


class BranchLineageRepository(Protocol):
    """Control-plane genealogy for research forks (not objective fold).

    Concrete adapters accept/return ``simulation.branching.BranchLineage``.
    """

    async def put_lineage(self, lineage: BranchLineage) -> BranchLineage: ...

    async def get_lineage(self, *, child_run_id: RunId) -> BranchLineage | None: ...

    async def list_children(
        self,
        *,
        parent_run_id: RunId,
        after_child_run_id: str | None = None,
        limit: int = 100,
    ) -> tuple[object, ...]: ...


class SubjectiveClonePort(Protocol):
    """Clone owner-scoped subjective stores into a child run as-of a tick.

    Must not clone cognition-trace rows, scientific evidence manifests, or
    stream-outbox cursors.
    """

    async def clone_as_of(
        self,
        *,
        parent_run_id: RunId,
        child_run_id: RunId,
        fork_tick: int,
    ) -> object: ...


def persistence_diagnostic_fields(
    *,
    run_id: RunId | None = None,
    tick: Tick | None = None,
    revision: WorldRevision | None = None,
    record_count: int | None = None,
    version: str | int | None = None,
    commit_hash: CommitHash | PayloadHash | str | None = None,
) -> dict[str, str | int]:
    """Secret-safe fields for repository DEBUG/ERROR logs.

    Allowed: run ID, tick/revision cursor, record counts, version, hash prefix.
    Never include seeds, full configs, snapshots, event payloads, or experiment
    metadata values.
    """
    fields: dict[str, str | int] = {}
    if run_id is not None:
        if type(run_id) is not RunId:
            raise TypeError("run_id must be RunId")
        fields["run_id"] = run_id.value
    if tick is not None:
        if type(tick) is not Tick:
            raise TypeError("tick must be Tick")
        fields["tick"] = tick.value
    if revision is not None:
        if type(revision) is not WorldRevision:
            raise TypeError("revision must be WorldRevision")
        fields["revision"] = revision.value
    if record_count is not None:
        fields["record_count"] = require_exact_nonneg_int("record_count", record_count)
    if version is not None:
        if isinstance(version, bool) or not isinstance(version, (str, int)):
            raise TypeError("version must be str or int")
        if isinstance(version, str) and not version:
            raise ValueError("version must be non-empty")
        if isinstance(version, int) and version < 0:
            raise ValueError("version must be a non-negative integer")
        fields["version"] = version
    if commit_hash is not None:
        if type(commit_hash) is CommitHash:
            digest = commit_hash.value
        elif type(commit_hash) is PayloadHash:
            digest = commit_hash.value
        elif isinstance(commit_hash, str):
            digest = require_commit_hash("commit_hash", commit_hash)
        else:
            raise TypeError("commit_hash must be CommitHash, PayloadHash, or str")
        fields["hash_prefix"] = digest[:_HASH_PREFIX_LEN]
    return fields


def _copy_events(name: str, values: Sequence[WorldEvent]) -> tuple[WorldEvent, ...]:
    if isinstance(values, (set, frozenset, Mapping)):
        raise TypeError(f"{name} must be an ordered sequence")
    if isinstance(values, (str, bytes, bytearray)) or not isinstance(values, Sequence):
        raise TypeError(f"{name} must be an ordered sequence")
    return normalize_events(values)
