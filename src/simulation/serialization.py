"""Strict versioned domain serialization boundary.

Codecs emit no logs. Errors expose only stable ``code`` and ``path`` metadata.
"""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import fields as dataclass_fields
from typing import TYPE_CHECKING, Any, Final, Literal, cast

if TYPE_CHECKING:
    from agents.cognition.subjective_value import ValuationRow

from agents.models import (
    AGENT_MODEL_VERSION,
    GOAL_MODEL_VERSION,
    Agent,
    AgentId,
    DriveActivation,
    DriveDisposition,
    DriveKind,
    DriveProfile,
    DriveState,
    Goal,
    GoalCondition,
    GoalHorizon,
    GoalId,
    GoalOriginKind,
    GoalOutcome,
    GoalOutcomeKind,
    GoalProgress,
    GoalProvenance,
    GoalRelationEdge,
    GoalRelationKind,
    GoalStatus,
    default_drive_profile,
    default_goal_outcome,
    default_goal_progress,
    default_goal_provenance,
)
from memory.codec import (
    RECONSTRUCTED_MEMORY_TYPE,
    RECONSTRUCTION_RECORD_TYPE,
    encode_reconstructed_memory,
    encode_reconstruction_record,
)
from memory.models import (
    Belief,
    BeliefId,
    CommunicatedTransmissionMeta,
    ConceptMention,
    EntityMention,
    MemoryEmbedding,
    MemoryId,
    MemoryLineage,
    MemoryProvenance,
    MemoryRelation,
    MemoryRunId,
    MemorySituationContext,
    MemorySourceKind,
    MemoryTrace,
    MentionId,
    ReconstructedMemory,
    ReconstructionId,
    ReconstructionRecord,
    RelationEndpoint,
    RelationEndpointKind,
)
from simulation.measurement_serialization import (
    MeasurementSerializationError,
    decode_instrument_state,
    decode_measurement_reading,
    encode_instrument_state,
    encode_measurement_reading,
    encode_measurement_unit,
)
from simulation.models import (
    LLM_REPLAY_REQUIREMENT,
    ExportMetadata,
    RunId,
    SimulationExport,
)
from social.models import (
    CommunicationEnvelope,
    EnvelopeId,
    Relationship,
    RelationshipId,
)
from world.actions import (
    ActionProposal,
    ActionRequest,
    AgentCommand,
    Amend,
    AnnotateRecord,
    Ask,
    AssertPossessionClaim,
    Attack,
    Build,
    CalibrateInstrument,
    ContributeCollectiveProject,
    CopyRecord,
    Craft,
    DamageRecord,
    DeclareCommitment,
    DepositRecord,
    Drink,
    Drop,
    Eat,
    Erase,
    EstablishRepository,
    Experiment,
    Feed,
    Flee,
    Give,
    Harvest,
    Help,
    IndexRepository,
    Inscribe,
    MaintainRepository,
    Measure,
    Move,
    NegotiateExchange,
    Repair,
    RetrieveRecord,
    Search,
    Sleep,
    StartCollectiveProject,
    Store,
    Take,
    Talk,
    Tell,
    TransferArtifact,
    Transport,
    Wait,
    agent_command_tag,
    require_agent_command,
)
from world.artifacts import (
    ArtifactContent,
    ArtifactKind,
    ArtifactRelation,
    DurableRecordGenre,
)
from world.communications import (
    CommunicationContent,
    CommunicationId,
    CommunicationRelation,
    CommunicationSourceBasis,
    DeclaredTransmission,
    StructuredUtterance,
    legacy_text_utterance,
)
from world.effects import (
    ActionCause,
    DeathCause,
    SystemCause,
    SystemEffectFamily,
)
from world.environment import HazardKind, Season, TemperatureBand
from world.events import (
    EVENT_SCHEMA_AUDIT_V1,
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
    AgentCreated,
    AgentEnteredWorld,
    AgentInitializationRecorded,
    ArtifactAnnotated,
    ArtifactCopied,
    ArtifactCreated,
    ArtifactDamaged,
    ArtifactDestroyed,
    ArtifactModified,
    ArtifactMoved,
    ArtifactPartiallyLost,
    Asked,
    Attacked,
    CommitmentDeclared,
    ContactRecorded,
    CorpseCustodyOpened,
    CraftStarted,
    Died,
    DisasterInfrastructureEffectRecord,
    DisasterInfrastructureTargetView,
    DisasterLocationTargetView,
    DisasterOutcome,
    DisasterResolved,
    DisasterResourceTargetView,
    DisasterStockEffectRecord,
    DisasterSurgeEffectRecord,
    DiseaseRowView,
    DiseaseStateChanged,
    Dropped,
    Drunk,
    Eaten,
    EcologicalResourceChanged,
    EnvironmentalHazardEnded,
    EnvironmentalHazardStarted,
    ExchangeCompleted,
    ExchangeProposed,
    ExchangeWithdrawn,
    ExperimentResolved,
    ExposureApplied,
    Fed,
    Fled,
    Given,
    Helped,
    InfrastructureConstructed,
    InfrastructureDamaged,
    InfrastructureDecayed,
    InfrastructureDestroyed,
    InfrastructureRepaired,
    InstrumentCalibrated,
    ItemCrafted,
    ItemStored,
    JourneyArrived,
    JourneyEnded,
    JourneyStarted,
    KinshipEdgeRecorded,
    LifecycleStageChanged,
    MeasurementTaken,
    Moved,
    NeedsApplied,
    OccurrenceContext,
    PossessionClaimAsserted,
    ProjectAbandoned,
    ProjectCompleted,
    ProjectContributed,
    ProjectCreated,
    ProjectShortage,
    PublicGoodBenefit,
    PublicGoodMaintained,
    PublicGoodOpposed,
    RepositoryEstablished,
    RepositoryIndexed,
    RepositoryMaintained,
    RepositoryMemberDeposited,
    RepositoryMemberRetrieved,
    RepositoryNeglected,
    ResourceHarvested,
    ResourceNodeDepleted,
    ResourceNodeRecovered,
    ResourcePressureRecorded,
    ResourceRegenerated,
    RouteConditionChanged,
    Searched,
    SeasonChanged,
    Slept,
    StructureBuilt,
    StructureRepaired,
    Taken,
    TakenFromCorpse,
    Talked,
    TemperatureBandChanged,
    Told,
    Transported,
    Waited,
    WeatherChanged,
    WorldEvent,
    require_event_details,
    target_id_for_details,
)
from world.identifiers import (
    EntityId,
    EventId,
    ProposalId,
    RecipeId,
    RequestId,
    WorldId,
    WorldRevision,
)
from world.models import (
    AgentBody,
    Item,
    LifeStatus,
    Location,
    PhysicalRules,
    Resource,
    Weather,
    canonical_physical_rules_bytes,
)
from world.observations import (
    CoarseHealth,
    ExchangeVisibleHolding,
    Observation,
    ObservationAudienceRole,
    ObservationProvenance,
    ObservationSourceKind,
    ObservedArtifact,
    ObservedCollectiveProject,
    ObservedCommunication,
    ObservedItem,
    ObservedItemPlacement,
    ObservedJourney,
    ObservedJourneyPhase,
    ObservedLifecycle,
    ObservedLocation,
    ObservedOccurrence,
    ObservedProjectContribution,
    ObservedRegionalContext,
    ObservedRepository,
    ObservedResource,
    ObservedSelf,
    ObservedStructure,
    VisibleBody,
    VisibleExit,
)
from world.regions import Journey
from world.values import (
    BodyCapacity,
    CarryCapacity,
    DayPhase,
    Fatigue,
    Health,
    Hunger,
    ItemCapacity,
    ItemKind,
    ItemLoad,
    ResourceKind,
    TemperatureCelsius,
    Thirst,
    UnitInterval,
    WeatherCondition,
)

SCHEMA_VERSION: Final[int] = 1
SCHEMA_VERSION_V2: Final[int] = 2
ACCEPTED_DOMAIN_SCHEMA_VERSIONS: Final[frozenset[int]] = frozenset(
    {SCHEMA_VERSION, SCHEMA_VERSION_V2}
)
_LOG = logging.getLogger(__name__)
EPISODIC_MEMORY_TRACE_VERSION: Final[int] = 1
EPISODIC_MEMORY_TRACE_TYPE: Final[str] = "episodic_memory_trace"
_INT64_MIN = -(2**63)
_INT64_MAX = 2**63 - 1

SerializableDomainValue = (
    Location
    | Item
    | Resource
    | Weather
    | AgentBody
    | PhysicalRules
    | Agent
    | Goal
    | MemoryTrace
    | ReconstructedMemory
    | ReconstructionRecord
    | Belief
    | Relationship
    | CommunicationEnvelope
    | AgentCommand
    | ActionProposal
    | Observation
    | WorldEvent
    | SimulationExport
)


class DomainSerializationError(ValueError):
    """Fail-closed codec error with stable metadata only."""

    def __init__(self, code: str, path: str) -> None:
        self.code = code
        self.path = path
        super().__init__(f"{code} at {path}")


def required_domain_schema(value: object) -> int:
    """Return the minimum domain envelope version for nested measurement data."""
    from world.events import (
        DiseaseStateChanged,
        EcologicalResourceChanged,
        InstrumentCalibrated,
        MeasurementTaken,
    )

    if type(value) in {Measure, CalibrateInstrument}:
        return SCHEMA_VERSION_V2
    if type(value) is ActionProposal:
        return required_domain_schema(value.command)
    if type(value) is WorldEvent:
        return (
            SCHEMA_VERSION_V2
            if type(value.details)
            in {
                MeasurementTaken,
                InstrumentCalibrated,
                DiseaseStateChanged,
                EcologicalResourceChanged,
                ResourcePressureRecorded,
                DisasterResolved,
            }
            else SCHEMA_VERSION
        )
    if type(value) is SimulationExport:
        return (
            SCHEMA_VERSION_V2
            if any(
                required_domain_schema(event) == SCHEMA_VERSION_V2
                for event in value.events
            )
            else SCHEMA_VERSION
        )
    if type(value) is Observation:
        measurement_kinds = {"measurement_taken", "instrument_calibrated"}
        if any(
            occurrence.kind in measurement_kinds for occurrence in value.occurrences
        ):
            return SCHEMA_VERSION_V2
        if any(
            getattr(item, "instrument", None) is not None
            or getattr(item, "reference", None) is not None
            for item in value.items
        ):
            return SCHEMA_VERSION_V2
    return SCHEMA_VERSION


def encode_domain(value: object) -> bytes:
    """Encode a supported immutable domain value to canonical UTF-8 bytes."""
    wire_schema = required_domain_schema(value)
    tag, data = _encode_top(value, path="$", wire_schema=wire_schema)
    envelope = {
        "data": data,
        "schema_version": wire_schema,
        "type": tag,
    }
    text = json.dumps(
        envelope,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return text.encode("utf-8")


def decode_domain(data: bytes) -> SerializableDomainValue:
    """Decode canonical domain bytes into an exact typed value."""
    if not isinstance(data, (bytes, bytearray)):
        raise DomainSerializationError("invalid_bytes", "$")
    if isinstance(data, bytearray):
        data = bytes(data)
    if data.startswith(b"\xef\xbb\xbf"):
        raise DomainSerializationError("bom_forbidden", "$")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DomainSerializationError("invalid_utf8", "$") from exc
    decoder = json.JSONDecoder(object_pairs_hook=_reject_duplicate_keys)
    try:
        payload, end = decoder.raw_decode(text)
    except json.JSONDecodeError as exc:
        raise DomainSerializationError("invalid_json", "$") from exc
    if end != len(text):
        raise DomainSerializationError("trailing_data", "$")
    if not isinstance(payload, dict):
        raise DomainSerializationError("invalid_envelope", "$")
    if set(payload) != {"schema_version", "type", "data"}:
        raise DomainSerializationError("invalid_envelope", "$")
    if payload["schema_version"] not in ACCEPTED_DOMAIN_SCHEMA_VERSIONS:
        raise DomainSerializationError("unsupported_schema_version", "$.schema_version")
    wire_schema = payload["schema_version"]
    type_tag = payload["type"]
    if not isinstance(type_tag, str):
        raise DomainSerializationError("invalid_type", "$.type")
    data_obj = payload["data"]
    if not isinstance(data_obj, dict):
        raise DomainSerializationError("invalid_data", "$.data")
    return _decode_top(type_tag, data_obj, path="$.data", wire_schema=wire_schema)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DomainSerializationError("duplicate_key", "$")
        result[key] = value
    return result


def _encode_top(
    value: object, *, path: str, wire_schema: int = 1
) -> tuple[str, dict[str, Any]]:
    if type(value) is ActionRequest:
        raise DomainSerializationError("unsupported_type", path)
    # Lifecycle/runtime authority values are intentionally wire-ineligible.
    value_module = getattr(type(value), "__module__", "")
    value_name = type(value).__name__
    if value_module.startswith("simulation.lifecycle") or value_name in {
        "WorldBootstrap",
        "WorldEngine",
        "TickToken",
        "ActionSubmission",
        "ActionResolution",
        "TickResult",
        "ObservationBatch",
    }:
        raise DomainSerializationError("unsupported_type", path)
    # Persistence DTOs use simulation.journal codecs, not schema-v1 export.
    if value_module == "simulation.persistence" or value_name in {
        "WorldSnapshot",
        "RunManifest",
        "TickCommit",
        "TickAppendRequest",
        "RunCreateRequest",
        "CommitHash",
        "PayloadHash",
        "SnapshotId",
        "ExperimentId",
        "ExperimentMetadata",
        "ExperimentRunAssignment",
        "ReplayRequest",
        "ReplayResult",
    }:
        raise DomainSerializationError("unsupported_type", path)
    if type(value) is Location:
        return "location", _encode_location(value)
    if type(value) is Item:
        return "item", _encode_item(value)
    if type(value) is Resource:
        return "resource", _encode_resource(value)
    if type(value) is Weather:
        return "weather", _encode_weather(value)
    if type(value) is AgentBody:
        return "agent_body", _encode_agent_body(value)
    if type(value) is PhysicalRules:
        return "physical_rules", _encode_physical_rules(value)
    if type(value) is Agent:
        return "agent", _encode_agent(value)
    if type(value) is Goal:
        return "goal", _encode_goal(value)
    if type(value) is MemoryTrace:
        return EPISODIC_MEMORY_TRACE_TYPE, _encode_memory_trace(value)
    if type(value) is ReconstructedMemory:
        return RECONSTRUCTED_MEMORY_TYPE, encode_reconstructed_memory(value)
    if type(value) is ReconstructionRecord:
        return RECONSTRUCTION_RECORD_TYPE, encode_reconstruction_record(value)
    if type(value) is Belief:
        return "belief", _encode_belief(value)
    if type(value) is Relationship:
        return "relationship", _encode_relationship(value)
    if type(value) is CommunicationEnvelope:
        return "communication_envelope", _encode_envelope(value)
    if type(value) is ActionProposal:
        return "action_proposal", _encode_proposal(value, wire_schema=wire_schema)
    if type(value) is Observation:
        return "observation", _encode_observation(value, wire_schema=wire_schema)
    if type(value) is WorldEvent:
        return "world_event", _encode_world_event(value, wire_schema=wire_schema)
    if type(value) is SimulationExport:
        return "simulation_export", _encode_export(value, wire_schema=wire_schema)
    try:
        command = require_agent_command(value)
    except TypeError as exc:
        raise DomainSerializationError("unsupported_type", path) from exc
    if (
        type(command) in {Measure, CalibrateInstrument}
        and wire_schema != SCHEMA_VERSION_V2
    ):
        raise DomainSerializationError("unsupported_schema_version", path)
    return agent_command_tag(command), _encode_command(command, wire_schema=wire_schema)


def _decode_top(
    tag: str, data: dict[str, Any], *, path: str, wire_schema: int = 1
) -> SerializableDomainValue:
    if tag == "location":
        return _decode_location(data, path=path)
    if tag == "item":
        return _decode_item(data, path=path)
    if tag == "resource":
        return _decode_resource(data, path=path)
    if tag == "weather":
        return _decode_weather(data, path=path)
    if tag == "agent_body":
        return _decode_agent_body(data, path=path)
    if tag == "physical_rules":
        return _decode_physical_rules(data, path=path)
    if tag == "agent":
        return _decode_agent(data, path=path)
    if tag == "goal":
        return _decode_goal(data, path=path)
    if tag == "memory_trace":
        raise DomainSerializationError("unsupported_legacy_memory_trace", path)
    if tag == EPISODIC_MEMORY_TRACE_TYPE:
        return _decode_memory_trace(data, path=path)
    if tag == RECONSTRUCTED_MEMORY_TYPE:
        return _decode_reconstructed_memory(data, path=path)
    if tag == RECONSTRUCTION_RECORD_TYPE:
        return _decode_reconstruction_record(data, path=path)
    if tag == "belief":
        return _decode_belief(data, path=path)
    if tag == "relationship":
        return _decode_relationship(data, path=path)
    if tag == "communication_envelope":
        return _decode_envelope(data, path=path)
    if tag == "action_proposal":
        return _decode_proposal(data, path=path, wire_schema=wire_schema)
    if tag == "observation":
        return _decode_observation(data, path=path, wire_schema=wire_schema)
    if tag == "world_event":
        return _decode_world_event(data, path=path, wire_schema=wire_schema)
    if tag == "simulation_export":
        return _decode_export(data, path=path, wire_schema=wire_schema)
    if tag in _COMMAND_TAGS:
        return require_agent_command(
            _decode_command(tag, data, path=path, wire_schema=wire_schema)
        )
    raise DomainSerializationError("unknown_type", "$.type")


_COMMAND_TAGS: Final[frozenset[str]] = frozenset(
    {
        "move",
        "search",
        "take",
        "drop",
        "give",
        "eat",
        "drink",
        "sleep",
        "talk",
        "ask",
        "tell",
        "help",
        "feed",
        "transport",
        "attack",
        "flee",
        "wait",
        "harvest",
        "craft",
        "build",
        "repair",
        "store",
        "inscribe",
        "amend",
        "erase",
        "transfer_artifact",
        "copy_record",
        "annotate_record",
        "damage_record",
        "experiment",
        "measure",
        "calibrate_instrument",
        "assert_possession_claim",
        "declare_commitment",
        "negotiate_exchange",
        "start_collective_project",
        "contribute_collective_project",
    }
)


def _require_keys(
    data: Mapping[str, Any],
    keys: set[str],
    *,
    path: str,
    optional: set[str] | None = None,
) -> None:
    allowed = keys if optional is None else keys | optional
    present = set(data)
    if not keys.issubset(present) or not present.issubset(allowed):
        raise DomainSerializationError("invalid_fields", path)


def _str_field(data: Mapping[str, Any], key: str, *, path: str) -> str:
    value = data[key]
    if not isinstance(value, str):
        raise DomainSerializationError("invalid_string", f"{path}.{key}")
    return value


def _int_field(data: Mapping[str, Any], key: str, *, path: str) -> int:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise DomainSerializationError("invalid_int", f"{path}.{key}")
    if value < _INT64_MIN or value > _INT64_MAX:
        raise DomainSerializationError("int_out_of_range", f"{path}.{key}")
    return value


def _float_field(data: Mapping[str, Any], key: str, *, path: str) -> float:
    value = data[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DomainSerializationError("invalid_float", f"{path}.{key}")
    number = float(value)
    if not math.isfinite(number):
        raise DomainSerializationError("non_finite_float", f"{path}.{key}")
    return 0.0 if number == 0.0 else number


def _optional_str(data: Mapping[str, Any], key: str, *, path: str) -> str | None:
    value = data[key]
    if value is None:
        return None
    if not isinstance(value, str):
        raise DomainSerializationError("invalid_string", f"{path}.{key}")
    return value


def _encode_content(value: object, *, path: str) -> object:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        if value < _INT64_MIN or value > _INT64_MAX:
            raise DomainSerializationError("int_out_of_range", path)
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise DomainSerializationError("non_finite_float", path)
        return 0.0 if value == 0.0 else value
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise DomainSerializationError("bytes_forbidden", path)
    if isinstance(value, Mapping):
        encoded: dict[str, object] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise DomainSerializationError("non_string_key", path)
            encoded[key] = _encode_content(item, path=f"{path}.{key}")
        return encoded
    if isinstance(value, Sequence):
        return [
            _encode_content(item, path=f"{path}[{index}]")
            for index, item in enumerate(value)
        ]
    raise DomainSerializationError("unsupported_content", path)


def _decode_content(value: object, *, path: str) -> object:
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        if value < _INT64_MIN or value > _INT64_MAX:
            raise DomainSerializationError("int_out_of_range", path)
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise DomainSerializationError("non_finite_float", path)
        return 0.0 if value == 0.0 else value
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return tuple(
            _decode_content(item, path=f"{path}[{index}]")
            for index, item in enumerate(value)
        )
    if isinstance(value, dict):
        return {
            key: _decode_content(item, path=f"{path}.{key}")
            for key, item in value.items()
            if _ensure_str_key(key, path=path) or True
        }
    raise DomainSerializationError("unsupported_content", path)


def _ensure_str_key(key: object, *, path: str) -> bool:
    if not isinstance(key, str):
        raise DomainSerializationError("non_string_key", path)
    return True


def _encode_location(value: Location) -> dict[str, Any]:
    return {
        "adjacent": [item.value for item in value.adjacent],
        "base_temperature": value.base_temperature.value,
        "body_capacity": value.body_capacity.value,
        "entity_id": value.entity_id.value,
        "item_capacity": value.item_capacity.value,
        "name": value.name,
        "shelter_factor": value.shelter_factor.value,
        "visibility_factor": value.visibility_factor.value,
    }


def _decode_location(data: dict[str, Any], *, path: str) -> Location:
    _require_keys(
        data,
        {
            "adjacent",
            "base_temperature",
            "body_capacity",
            "entity_id",
            "item_capacity",
            "name",
            "shelter_factor",
            "visibility_factor",
        },
        path=path,
    )
    adjacent_raw = data["adjacent"]
    if not isinstance(adjacent_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.adjacent")
    try:
        adjacent = tuple(
            EntityId(_require_list_str(item, path=f"{path}.adjacent[{index}]"))
            for index, item in enumerate(adjacent_raw)
        )
        return Location(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            name=_str_field(data, "name", path=path),
            adjacent=adjacent,
            body_capacity=BodyCapacity(_int_field(data, "body_capacity", path=path)),
            item_capacity=ItemCapacity(_int_field(data, "item_capacity", path=path)),
            base_temperature=TemperatureCelsius(
                _float_field(data, "base_temperature", path=path)
            ),
            shelter_factor=UnitInterval(
                _float_field(data, "shelter_factor", path=path)
            ),
            visibility_factor=UnitInterval(
                _float_field(data, "visibility_factor", path=path)
            ),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_item(value: Item) -> dict[str, Any]:
    return {
        "entity_id": value.entity_id.value,
        "holder_id": None if value.holder_id is None else value.holder_id.value,
        "kind": value.kind.value,
        "load": value.load.value,
        "location_id": None if value.location_id is None else value.location_id.value,
        "name": value.name,
    }


def _decode_item(data: dict[str, Any], *, path: str) -> Item:
    _require_keys(
        data,
        {"entity_id", "name", "kind", "load", "location_id", "holder_id"},
        path=path,
    )
    location = _optional_str(data, "location_id", path=path)
    holder = _optional_str(data, "holder_id", path=path)
    try:
        return Item(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            name=_str_field(data, "name", path=path),
            kind=ItemKind(_str_field(data, "kind", path=path)),
            load=ItemLoad(_int_field(data, "load", path=path)),
            location_id=None if location is None else EntityId(location),
            holder_id=None if holder is None else EntityId(holder),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_resource(value: Resource) -> dict[str, Any]:
    return {
        "entity_id": value.entity_id.value,
        "kind": value.kind.value,
        "location_id": value.location_id.value,
        "maximum_quantity": value.maximum_quantity,
        "name": value.name,
        "quantity": value.quantity,
        "regeneration_per_tick": value.regeneration_per_tick,
        "unit": value.unit,
    }


def _decode_resource(data: dict[str, Any], *, path: str) -> Resource:
    _require_keys(
        data,
        {
            "entity_id",
            "name",
            "kind",
            "location_id",
            "quantity",
            "maximum_quantity",
            "regeneration_per_tick",
            "unit",
        },
        path=path,
    )
    try:
        return Resource(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            name=_str_field(data, "name", path=path),
            kind=ResourceKind(_str_field(data, "kind", path=path)),
            location_id=EntityId(_str_field(data, "location_id", path=path)),
            quantity=_float_field(data, "quantity", path=path),
            maximum_quantity=_float_field(data, "maximum_quantity", path=path),
            regeneration_per_tick=_float_field(
                data, "regeneration_per_tick", path=path
            ),
            unit=_str_field(data, "unit", path=path),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_weather(value: Weather) -> dict[str, Any]:
    return {
        "condition": value.condition.value,
        "location_id": value.location_id.value,
    }


def _decode_weather(data: dict[str, Any], *, path: str) -> Weather:
    _require_keys(data, {"location_id", "condition"}, path=path)
    try:
        return Weather(
            location_id=EntityId(_str_field(data, "location_id", path=path)),
            condition=WeatherCondition(_str_field(data, "condition", path=path)),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_physical_rules(value: PhysicalRules) -> dict[str, Any]:
    try:
        payload = json.loads(canonical_physical_rules_bytes(value).decode("utf-8"))
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DomainSerializationError("invalid_model", "$") from exc
    if not isinstance(payload, dict):
        raise DomainSerializationError("invalid_model", "$")
    return payload


def _decode_physical_rules(data: dict[str, Any], *, path: str) -> PhysicalRules:
    required = {
        "attack_damage_max_exclusive",
        "attack_damage_min",
        "attack_hit_probability",
        "day_end_hour",
        "day_start_hour",
        "day_visibility_factor",
        "drink_thirst_relief",
        "eat_hunger_relief",
        "exposure_damage",
        "exposure_high_celsius",
        "exposure_low_celsius",
        "fatigue_damage",
        "flee_fatigue",
        "flee_success_probability",
        "feed_hunger_relief",
        "feed_thirst_relief",
        "help_fatigue",
        "help_health_gain",
        "hours_per_day",
        "hunger_damage",
        "metabolism_fatigue",
        "metabolism_hunger",
        "metabolism_thirst",
        "move_fatigue",
        "night_visibility_factor",
        "phase_temperature_offset",
        "resource_extraction_amount",
        "search_base_probability",
        "search_visibility_weight",
        "sleep_fatigue_recovery",
        "temperature_lerp_factor",
        "thirst_damage",
        "transport_fatigue",
        "version",
        "weather_period_ticks",
        "weather_temperature_offset",
        "weather_transitions",
        "weather_visibility",
    }
    care_fields = {"feed_hunger_relief", "feed_thirst_relief", "transport_fatigue"}
    if set(data) == required - care_fields:
        # Explicit pre-care accepted shape. Partial additions and unknown fields
        # still reject; legacy records acquire only the original default costs.
        from world.models import default_physical_rules

        defaults = default_physical_rules()
        data = {**data, **{name: getattr(defaults, name) for name in care_fields}}
    _require_keys(data, required, path=path)
    try:
        phase_raw = data["phase_temperature_offset"]
        weather_vis_raw = data["weather_visibility"]
        weather_temp_raw = data["weather_temperature_offset"]
        transitions_raw = data["weather_transitions"]
        if not isinstance(phase_raw, dict):
            raise DomainSerializationError(
                "invalid_object", f"{path}.phase_temperature_offset"
            )
        if not isinstance(weather_vis_raw, dict):
            raise DomainSerializationError(
                "invalid_object", f"{path}.weather_visibility"
            )
        if not isinstance(weather_temp_raw, dict):
            raise DomainSerializationError(
                "invalid_object", f"{path}.weather_temperature_offset"
            )
        if not isinstance(transitions_raw, dict):
            raise DomainSerializationError(
                "invalid_object", f"{path}.weather_transitions"
            )
        phase_offset = {
            DayPhase(key): _float_field(
                phase_raw, key, path=f"{path}.phase_temperature_offset"
            )
            for key in phase_raw
        }
        weather_visibility = {
            WeatherCondition(key): _float_field(
                weather_vis_raw, key, path=f"{path}.weather_visibility"
            )
            for key in weather_vis_raw
        }
        weather_temperature_offset = {
            WeatherCondition(key): _float_field(
                weather_temp_raw, key, path=f"{path}.weather_temperature_offset"
            )
            for key in weather_temp_raw
        }
        weather_transitions: dict[WeatherCondition, dict[WeatherCondition, float]] = {}
        for source_key, row_raw in transitions_raw.items():
            if not isinstance(row_raw, dict):
                raise DomainSerializationError(
                    "invalid_object",
                    f"{path}.weather_transitions.{source_key}",
                )
            weather_transitions[WeatherCondition(str(source_key))] = {
                WeatherCondition(str(target_key)): _float_field(
                    row_raw,
                    str(target_key),
                    path=f"{path}.weather_transitions.{source_key}",
                )
                for target_key in row_raw
            }
        return PhysicalRules(
            version=_str_field(data, "version", path=path),
            hours_per_day=_int_field(data, "hours_per_day", path=path),
            day_start_hour=_int_field(data, "day_start_hour", path=path),
            day_end_hour=_int_field(data, "day_end_hour", path=path),
            metabolism_hunger=_float_field(data, "metabolism_hunger", path=path),
            metabolism_thirst=_float_field(data, "metabolism_thirst", path=path),
            metabolism_fatigue=_float_field(data, "metabolism_fatigue", path=path),
            hunger_damage=_float_field(data, "hunger_damage", path=path),
            thirst_damage=_float_field(data, "thirst_damage", path=path),
            fatigue_damage=_float_field(data, "fatigue_damage", path=path),
            exposure_damage=_float_field(data, "exposure_damage", path=path),
            exposure_low_celsius=_float_field(data, "exposure_low_celsius", path=path),
            exposure_high_celsius=_float_field(
                data, "exposure_high_celsius", path=path
            ),
            temperature_lerp_factor=_float_field(
                data, "temperature_lerp_factor", path=path
            ),
            move_fatigue=_float_field(data, "move_fatigue", path=path),
            flee_fatigue=_float_field(data, "flee_fatigue", path=path),
            help_fatigue=_float_field(data, "help_fatigue", path=path),
            feed_hunger_relief=_float_field(data, "feed_hunger_relief", path=path),
            feed_thirst_relief=_float_field(data, "feed_thirst_relief", path=path),
            transport_fatigue=_float_field(data, "transport_fatigue", path=path),
            sleep_fatigue_recovery=_float_field(
                data, "sleep_fatigue_recovery", path=path
            ),
            eat_hunger_relief=_float_field(data, "eat_hunger_relief", path=path),
            drink_thirst_relief=_float_field(data, "drink_thirst_relief", path=path),
            help_health_gain=_float_field(data, "help_health_gain", path=path),
            attack_hit_probability=_float_field(
                data, "attack_hit_probability", path=path
            ),
            attack_damage_min=_int_field(data, "attack_damage_min", path=path),
            attack_damage_max_exclusive=_int_field(
                data, "attack_damage_max_exclusive", path=path
            ),
            flee_success_probability=_float_field(
                data, "flee_success_probability", path=path
            ),
            search_base_probability=_float_field(
                data, "search_base_probability", path=path
            ),
            search_visibility_weight=_float_field(
                data, "search_visibility_weight", path=path
            ),
            resource_extraction_amount=_float_field(
                data, "resource_extraction_amount", path=path
            ),
            weather_period_ticks=_int_field(data, "weather_period_ticks", path=path),
            day_visibility_factor=_float_field(
                data, "day_visibility_factor", path=path
            ),
            night_visibility_factor=_float_field(
                data, "night_visibility_factor", path=path
            ),
            weather_visibility=weather_visibility,
            weather_temperature_offset=weather_temperature_offset,
            phase_temperature_offset=phase_offset,
            weather_transitions=weather_transitions,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_agent_body(value: AgentBody) -> dict[str, Any]:
    return {
        "carry_capacity": value.carry_capacity.value,
        "entity_id": value.entity_id.value,
        "fatigue": value.fatigue.value,
        "health": value.health.value,
        "hunger": value.hunger.value,
        "inventory": [item.value for item in value.inventory],
        "life_status": value.life_status.value,
        "location_id": value.location_id.value,
        "temperature": value.temperature.value,
        "thirst": value.thirst.value,
    }


def _decode_agent_body(data: dict[str, Any], *, path: str) -> AgentBody:
    _require_keys(
        data,
        {
            "entity_id",
            "location_id",
            "health",
            "hunger",
            "thirst",
            "fatigue",
            "temperature",
            "inventory",
            "life_status",
            "carry_capacity",
        },
        path=path,
    )
    inventory_raw = data["inventory"]
    if not isinstance(inventory_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.inventory")
    try:
        inventory = tuple(
            EntityId(_require_list_str(item, path=f"{path}.inventory[{index}]"))
            for index, item in enumerate(inventory_raw)
        )
        return AgentBody(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            location_id=EntityId(_str_field(data, "location_id", path=path)),
            health=Health(_float_field(data, "health", path=path)),
            hunger=Hunger(_float_field(data, "hunger", path=path)),
            thirst=Thirst(_float_field(data, "thirst", path=path)),
            fatigue=Fatigue(_float_field(data, "fatigue", path=path)),
            temperature=TemperatureCelsius(
                _float_field(data, "temperature", path=path)
            ),
            inventory=inventory,
            life_status=LifeStatus(_str_field(data, "life_status", path=path)),
            carry_capacity=CarryCapacity(_int_field(data, "carry_capacity", path=path)),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _require_list_str(value: object, *, path: str) -> str:
    if not isinstance(value, str):
        raise DomainSerializationError("invalid_string", path)
    return value


_LEGACY_GOAL_KEYS: Final[set[str]] = {
    "goal_id",
    "owner_id",
    "description",
    "priority",
    "status",
}
_GOAL_V2_KEYS: Final[set[str]] = _LEGACY_GOAL_KEYS | {
    "model_version",
    "outcome",
    "progress",
}
_GOAL_V3_KEYS: Final[set[str]] = _GOAL_V2_KEYS | {
    "belief_refs",
    "confidence",
    "created_tick",
    "deadline_tick",
    "dependency_ids",
    "drive_links",
    "failure_conditions",
    "horizon",
    "parent_goal_id",
    "provenance",
    "relations",
    "self_model_refs",
    "success_conditions",
}
_LEGACY_AGENT_KEYS: Final[set[str]] = {"agent_id", "name", "goals"}
_AGENT_V2_KEYS: Final[set[str]] = _LEGACY_AGENT_KEYS | {"model_version", "drives"}


def _encode_goal_outcome(value: GoalOutcome) -> dict[str, Any]:
    payload: dict[str, Any] = {"kind": value.kind.value}
    if value.drive_kind is not None:
        payload["drive_kind"] = value.drive_kind.value
    if value.place_id is not None:
        payload["place_id"] = value.place_id
    if value.entity_id is not None:
        payload["entity_id"] = value.entity_id
    if value.counterpart_id is not None:
        payload["counterpart_id"] = value.counterpart_id.value
    if value.outcome_code is not None:
        payload["outcome_code"] = value.outcome_code
    return payload


def _decode_goal_outcome(data: dict[str, Any], *, path: str) -> GoalOutcome:
    if "kind" not in data:
        raise DomainSerializationError("invalid_fields", path)
    kind_raw = data["kind"]
    if not isinstance(kind_raw, str):
        raise DomainSerializationError("invalid_string", f"{path}.kind")
    try:
        kind = GoalOutcomeKind(kind_raw)
    except ValueError as exc:
        raise DomainSerializationError("invalid_enum", f"{path}.kind") from exc
    allowed = {"kind"}
    drive_kind: DriveKind | None = None
    place_id: str | None = None
    entity_id: str | None = None
    counterpart_id: AgentId | None = None
    outcome_code: str | None = None
    if "drive_kind" in data:
        allowed.add("drive_kind")
        drive_raw = data["drive_kind"]
        if not isinstance(drive_raw, str):
            raise DomainSerializationError("invalid_string", f"{path}.drive_kind")
        try:
            drive_kind = DriveKind(drive_raw)
        except ValueError as exc:
            raise DomainSerializationError(
                "invalid_enum", f"{path}.drive_kind"
            ) from exc
    if "place_id" in data:
        allowed.add("place_id")
        place_id = _str_field(data, "place_id", path=path)
    if "entity_id" in data:
        allowed.add("entity_id")
        entity_id = _str_field(data, "entity_id", path=path)
    if "counterpart_id" in data:
        allowed.add("counterpart_id")
        counterpart_id = AgentId(_str_field(data, "counterpart_id", path=path))
    if "outcome_code" in data:
        allowed.add("outcome_code")
        outcome_code = _str_field(data, "outcome_code", path=path)
    if set(data) != allowed:
        raise DomainSerializationError("invalid_fields", path)
    try:
        return GoalOutcome(
            kind=kind,
            drive_kind=drive_kind,
            place_id=place_id,
            entity_id=entity_id,
            counterpart_id=counterpart_id,
            outcome_code=outcome_code,
        )
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_goal_progress(value: GoalProgress) -> dict[str, Any]:
    return {
        "confidence": value.confidence,
        "estimate": value.estimate,
        "horizon_ticks": value.horizon_ticks,
        "stall_count": value.stall_count,
    }


def _decode_goal_progress(data: dict[str, Any], *, path: str) -> GoalProgress:
    _require_keys(
        data, {"estimate", "confidence", "stall_count", "horizon_ticks"}, path=path
    )
    try:
        return GoalProgress(
            estimate=_float_field(data, "estimate", path=path),
            confidence=_float_field(data, "confidence", path=path),
            stall_count=_int_field(data, "stall_count", path=path),
            horizon_ticks=_int_field(data, "horizon_ticks", path=path),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_drive_disposition(value: DriveDisposition) -> dict[str, Any]:
    return {
        "baseline": value.baseline,
        "kind": value.kind.value,
        "sensitivity": value.sensitivity,
    }


def _decode_drive_disposition(data: dict[str, Any], *, path: str) -> DriveDisposition:
    _require_keys(data, {"kind", "baseline", "sensitivity"}, path=path)
    try:
        return DriveDisposition(
            kind=DriveKind(_str_field(data, "kind", path=path)),
            baseline=_float_field(data, "baseline", path=path),
            sensitivity=_float_field(data, "sensitivity", path=path),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_drive_profile(value: DriveProfile) -> dict[str, Any]:
    return {
        "dispositions": [
            _encode_drive_disposition(item) for item in value.dispositions
        ],
        "owner_id": value.owner_id.value,
    }


def _decode_drive_profile(data: dict[str, Any], *, path: str) -> DriveProfile:
    _require_keys(data, {"owner_id", "dispositions"}, path=path)
    dispositions_raw = data["dispositions"]
    if not isinstance(dispositions_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.dispositions")
    try:
        dispositions = tuple(
            _decode_drive_disposition(item, path=f"{path}.dispositions[{index}]")
            for index, item in enumerate(dispositions_raw)
            if _ensure_dict(item, path=f"{path}.dispositions[{index}]") or True
        )
        return DriveProfile(
            owner_id=AgentId(_str_field(data, "owner_id", path=path)),
            dispositions=dispositions,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_drive_activation(value: DriveActivation) -> dict[str, Any]:
    return {
        "activation": value.activation,
        "confidence": value.confidence,
        "kind": value.kind.value,
        "urgency": value.urgency,
    }


def _decode_drive_activation(data: dict[str, Any], *, path: str) -> DriveActivation:
    _require_keys(data, {"kind", "activation", "urgency", "confidence"}, path=path)
    try:
        return DriveActivation(
            kind=DriveKind(_str_field(data, "kind", path=path)),
            activation=_float_field(data, "activation", path=path),
            urgency=_float_field(data, "urgency", path=path),
            confidence=_float_field(data, "confidence", path=path),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_drive_state(value: DriveState) -> dict[str, Any]:
    return {
        "activations": [_encode_drive_activation(item) for item in value.activations],
        "owner_id": value.owner_id.value,
    }


def _decode_drive_state(data: dict[str, Any], *, path: str) -> DriveState:
    _require_keys(data, {"owner_id", "activations"}, path=path)
    activations_raw = data["activations"]
    if not isinstance(activations_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.activations")
    try:
        activations = tuple(
            _decode_drive_activation(item, path=f"{path}.activations[{index}]")
            for index, item in enumerate(activations_raw)
            if _ensure_dict(item, path=f"{path}.activations[{index}]") or True
        )
        return DriveState(
            owner_id=AgentId(_str_field(data, "owner_id", path=path)),
            activations=activations,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_goal_provenance(value: GoalProvenance) -> dict[str, Any]:
    payload: dict[str, Any] = {"origin_kind": value.origin_kind.value}
    if value.template_code is not None:
        payload["template_code"] = value.template_code
    if value.source_goal_id is not None:
        payload["source_goal_id"] = value.source_goal_id.value
    return payload


def _decode_goal_provenance(data: dict[str, Any], *, path: str) -> GoalProvenance:
    if "origin_kind" not in data:
        raise DomainSerializationError("invalid_fields", path)
    allowed = {"origin_kind"}
    try:
        origin_kind = GoalOriginKind(_str_field(data, "origin_kind", path=path))
    except ValueError as exc:
        raise DomainSerializationError("invalid_enum", f"{path}.origin_kind") from exc
    template_code: str | None = None
    source_goal_id: GoalId | None = None
    if "template_code" in data:
        allowed.add("template_code")
        template_code = _str_field(data, "template_code", path=path)
    if "source_goal_id" in data:
        allowed.add("source_goal_id")
        source_goal_id = GoalId(_str_field(data, "source_goal_id", path=path))
    if set(data) != allowed:
        raise DomainSerializationError("invalid_fields", path)
    try:
        return GoalProvenance(
            origin_kind=origin_kind,
            template_code=template_code,
            source_goal_id=source_goal_id,
        )
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_goal_relation(value: GoalRelationEdge) -> dict[str, Any]:
    return {
        "kind": value.kind.value,
        "target_goal_id": value.target_goal_id.value,
    }


def _decode_goal_relation(data: dict[str, Any], *, path: str) -> GoalRelationEdge:
    _require_keys(data, {"kind", "target_goal_id"}, path=path)
    try:
        return GoalRelationEdge(
            kind=GoalRelationKind(_str_field(data, "kind", path=path)),
            target_goal_id=GoalId(_str_field(data, "target_goal_id", path=path)),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_goal_condition(value: GoalCondition) -> dict[str, Any]:
    return {"outcome": _encode_goal_outcome(value.outcome)}


def _decode_goal_condition(data: dict[str, Any], *, path: str) -> GoalCondition:
    _require_keys(data, {"outcome"}, path=path)
    outcome_raw = data["outcome"]
    if not isinstance(outcome_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.outcome")
    try:
        return GoalCondition(
            outcome=_decode_goal_outcome(outcome_raw, path=f"{path}.outcome")
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _decode_goal_id_list(raw: object, *, path: str) -> tuple[GoalId, ...]:
    if not isinstance(raw, list):
        raise DomainSerializationError("invalid_array", path)
    out: list[GoalId] = []
    for index, item in enumerate(raw):
        if not isinstance(item, str):
            raise DomainSerializationError("invalid_string", f"{path}[{index}]")
        try:
            out.append(GoalId(item))
        except (TypeError, ValueError) as exc:
            raise DomainSerializationError("invalid_model", f"{path}[{index}]") from exc
    return tuple(out)


def _decode_str_list(raw: object, *, path: str) -> tuple[str, ...]:
    if not isinstance(raw, list):
        raise DomainSerializationError("invalid_array", path)
    out: list[str] = []
    for index, item in enumerate(raw):
        if not isinstance(item, str):
            raise DomainSerializationError("invalid_string", f"{path}[{index}]")
        out.append(item)
    return tuple(out)


def _decode_drive_kind_list(raw: object, *, path: str) -> tuple[DriveKind, ...]:
    if not isinstance(raw, list):
        raise DomainSerializationError("invalid_array", path)
    out: list[DriveKind] = []
    for index, item in enumerate(raw):
        if not isinstance(item, str):
            raise DomainSerializationError("invalid_string", f"{path}[{index}]")
        try:
            out.append(DriveKind(item))
        except ValueError as exc:
            raise DomainSerializationError("invalid_enum", f"{path}[{index}]") from exc
    return tuple(out)


def _decode_goal_relation_list(
    raw: object, *, path: str
) -> tuple[GoalRelationEdge, ...]:
    if not isinstance(raw, list):
        raise DomainSerializationError("invalid_array", path)
    out: list[GoalRelationEdge] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise DomainSerializationError("invalid_object", f"{path}[{index}]")
        out.append(_decode_goal_relation(item, path=f"{path}[{index}]"))
    return tuple(out)


def _decode_goal_condition_list(raw: object, *, path: str) -> tuple[GoalCondition, ...]:
    if not isinstance(raw, list):
        raise DomainSerializationError("invalid_array", path)
    out: list[GoalCondition] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise DomainSerializationError("invalid_object", f"{path}[{index}]")
        out.append(_decode_goal_condition(item, path=f"{path}[{index}]"))
    return tuple(out)


def _goal_from_v2_fields(
    *,
    goal_id: GoalId,
    owner_id: AgentId,
    description: str,
    priority: float,
    status: GoalStatus,
    outcome: GoalOutcome,
    progress: GoalProgress,
) -> Goal:
    """Intentional v2→v3 upgrade with documented hierarchical defaults."""
    return Goal(
        goal_id=goal_id,
        owner_id=owner_id,
        description=description,
        priority=priority,
        status=status,
        outcome=outcome,
        progress=progress,
        horizon=GoalHorizon.MEDIUM_TERM,
        confidence=progress.confidence,
        provenance=default_goal_provenance(),
        created_tick=0,
        deadline_tick=None,
        parent_goal_id=None,
        dependency_ids=(),
        relations=(),
        drive_links=(),
        belief_refs=(),
        self_model_refs=(),
        success_conditions=(),
        failure_conditions=(),
    )


def _encode_goal(value: Goal) -> dict[str, Any]:
    if value.outcome is None or value.progress is None or value.provenance is None:
        raise DomainSerializationError("invalid_model", "$")
    if value.confidence is None:
        raise DomainSerializationError("invalid_model", "$")
    return {
        "belief_refs": list(value.belief_refs),
        "confidence": value.confidence,
        "created_tick": value.created_tick,
        "deadline_tick": value.deadline_tick,
        "dependency_ids": [item.value for item in value.dependency_ids],
        "description": value.description,
        "drive_links": [item.value for item in value.drive_links],
        "failure_conditions": [
            _encode_goal_condition(item) for item in value.failure_conditions
        ],
        "goal_id": value.goal_id.value,
        "horizon": value.horizon.value,
        "model_version": GOAL_MODEL_VERSION,
        "outcome": _encode_goal_outcome(value.outcome),
        "owner_id": value.owner_id.value,
        "parent_goal_id": (
            None if value.parent_goal_id is None else value.parent_goal_id.value
        ),
        "priority": value.priority,
        "progress": _encode_goal_progress(value.progress),
        "provenance": _encode_goal_provenance(value.provenance),
        "relations": [_encode_goal_relation(item) for item in value.relations],
        "self_model_refs": list(value.self_model_refs),
        "status": value.status.value,
        "success_conditions": [
            _encode_goal_condition(item) for item in value.success_conditions
        ],
    }


def _decode_goal(data: dict[str, Any], *, path: str) -> Goal:
    present = set(data)
    if present == _LEGACY_GOAL_KEYS:
        # Intentional v1→v3 upgrade: default structured outcome/progress + hierarchy.
        try:
            progress = default_goal_progress()
            return _goal_from_v2_fields(
                goal_id=GoalId(_str_field(data, "goal_id", path=path)),
                owner_id=AgentId(_str_field(data, "owner_id", path=path)),
                description=_str_field(data, "description", path=path),
                priority=_float_field(data, "priority", path=path),
                status=GoalStatus(_str_field(data, "status", path=path)),
                outcome=default_goal_outcome(),
                progress=progress,
            )
        except DomainSerializationError:
            raise
        except (TypeError, ValueError) as exc:
            raise DomainSerializationError("invalid_model", path) from exc
    if "model_version" not in data:
        raise DomainSerializationError(
            "unsupported_schema_version", f"{path}.model_version"
        )
    model_version = _int_field(data, "model_version", path=path)
    if model_version == 2:
        _require_keys(data, _GOAL_V2_KEYS, path=path)
        outcome_raw = data["outcome"]
        progress_raw = data["progress"]
        if not isinstance(outcome_raw, dict):
            raise DomainSerializationError("invalid_object", f"{path}.outcome")
        if not isinstance(progress_raw, dict):
            raise DomainSerializationError("invalid_object", f"{path}.progress")
        try:
            progress = _decode_goal_progress(progress_raw, path=f"{path}.progress")
            return _goal_from_v2_fields(
                goal_id=GoalId(_str_field(data, "goal_id", path=path)),
                owner_id=AgentId(_str_field(data, "owner_id", path=path)),
                description=_str_field(data, "description", path=path),
                priority=_float_field(data, "priority", path=path),
                status=GoalStatus(_str_field(data, "status", path=path)),
                outcome=_decode_goal_outcome(outcome_raw, path=f"{path}.outcome"),
                progress=progress,
            )
        except DomainSerializationError:
            raise
        except (TypeError, ValueError) as exc:
            raise DomainSerializationError("invalid_model", path) from exc
    if model_version != GOAL_MODEL_VERSION:
        raise DomainSerializationError(
            "unsupported_schema_version", f"{path}.model_version"
        )
    _require_keys(data, _GOAL_V3_KEYS, path=path)
    outcome_raw = data["outcome"]
    progress_raw = data["progress"]
    provenance_raw = data["provenance"]
    if not isinstance(outcome_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.outcome")
    if not isinstance(progress_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.progress")
    if not isinstance(provenance_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.provenance")
    parent_raw = data["parent_goal_id"]
    parent_goal_id: GoalId | None
    if parent_raw is None:
        parent_goal_id = None
    elif isinstance(parent_raw, str):
        try:
            parent_goal_id = GoalId(parent_raw)
        except (TypeError, ValueError) as exc:
            raise DomainSerializationError(
                "invalid_model", f"{path}.parent_goal_id"
            ) from exc
    else:
        raise DomainSerializationError("invalid_string", f"{path}.parent_goal_id")
    deadline_raw = data["deadline_tick"]
    deadline_tick: int | None
    if deadline_raw is None:
        deadline_tick = None
    elif isinstance(deadline_raw, bool) or not isinstance(deadline_raw, int):
        raise DomainSerializationError("invalid_int", f"{path}.deadline_tick")
    else:
        deadline_tick = deadline_raw
    try:
        return Goal(
            goal_id=GoalId(_str_field(data, "goal_id", path=path)),
            owner_id=AgentId(_str_field(data, "owner_id", path=path)),
            description=_str_field(data, "description", path=path),
            priority=_float_field(data, "priority", path=path),
            status=GoalStatus(_str_field(data, "status", path=path)),
            outcome=_decode_goal_outcome(outcome_raw, path=f"{path}.outcome"),
            progress=_decode_goal_progress(progress_raw, path=f"{path}.progress"),
            horizon=GoalHorizon(_str_field(data, "horizon", path=path)),
            confidence=_float_field(data, "confidence", path=path),
            provenance=_decode_goal_provenance(
                provenance_raw, path=f"{path}.provenance"
            ),
            created_tick=_int_field(data, "created_tick", path=path),
            deadline_tick=deadline_tick,
            parent_goal_id=parent_goal_id,
            dependency_ids=_decode_goal_id_list(
                data["dependency_ids"], path=f"{path}.dependency_ids"
            ),
            relations=_decode_goal_relation_list(
                data["relations"], path=f"{path}.relations"
            ),
            drive_links=_decode_drive_kind_list(
                data["drive_links"], path=f"{path}.drive_links"
            ),
            belief_refs=_decode_str_list(
                data["belief_refs"], path=f"{path}.belief_refs"
            ),
            self_model_refs=_decode_str_list(
                data["self_model_refs"], path=f"{path}.self_model_refs"
            ),
            success_conditions=_decode_goal_condition_list(
                data["success_conditions"], path=f"{path}.success_conditions"
            ),
            failure_conditions=_decode_goal_condition_list(
                data["failure_conditions"], path=f"{path}.failure_conditions"
            ),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_agent(value: Agent) -> dict[str, Any]:
    if value.drives is None:
        raise DomainSerializationError("invalid_model", "$")
    return {
        "agent_id": value.agent_id.value,
        "drives": _encode_drive_profile(value.drives),
        "goals": [_encode_goal(goal) for goal in value.goals],
        "model_version": AGENT_MODEL_VERSION,
        "name": value.name,
    }


def _decode_agent(data: dict[str, Any], *, path: str) -> Agent:
    present = set(data)
    if present == _LEGACY_AGENT_KEYS:
        goals_raw = data["goals"]
        if not isinstance(goals_raw, list):
            raise DomainSerializationError("invalid_array", f"{path}.goals")
        try:
            agent_id = AgentId(_str_field(data, "agent_id", path=path))
            goals = tuple(
                _decode_goal(item, path=f"{path}.goals[{index}]")
                for index, item in enumerate(goals_raw)
                if _ensure_dict(item, path=f"{path}.goals[{index}]") or True
            )
            return Agent(
                agent_id=agent_id,
                name=_str_field(data, "name", path=path),
                goals=goals,
                drives=default_drive_profile(agent_id),
            )
        except DomainSerializationError:
            raise
        except (TypeError, ValueError) as exc:
            raise DomainSerializationError("invalid_model", path) from exc
    if "model_version" not in data:
        raise DomainSerializationError(
            "unsupported_schema_version", f"{path}.model_version"
        )
    model_version = _int_field(data, "model_version", path=path)
    if model_version != AGENT_MODEL_VERSION:
        raise DomainSerializationError(
            "unsupported_schema_version", f"{path}.model_version"
        )
    _require_keys(data, _AGENT_V2_KEYS, path=path)
    goals_raw = data["goals"]
    drives_raw = data["drives"]
    if not isinstance(goals_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.goals")
    if not isinstance(drives_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.drives")
    try:
        goals = tuple(
            _decode_goal(item, path=f"{path}.goals[{index}]")
            for index, item in enumerate(goals_raw)
            if _ensure_dict(item, path=f"{path}.goals[{index}]") or True
        )
        return Agent(
            agent_id=AgentId(_str_field(data, "agent_id", path=path)),
            name=_str_field(data, "name", path=path),
            goals=goals,
            drives=_decode_drive_profile(drives_raw, path=f"{path}.drives"),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _ensure_dict(value: object, *, path: str) -> bool:
    if not isinstance(value, dict):
        raise DomainSerializationError("invalid_object", path)
    return True


def _encode_memory_trace(value: MemoryTrace) -> dict[str, Any]:
    return {
        "access_count": value.access_count,
        "concepts": [
            {"concept": item.concept, "mention_id": item.mention_id.value}
            for item in value.concepts
        ],
        "confidence": value.confidence,
        "context": {
            "location_id": (
                None
                if value.context.location_id is None
                else value.context.location_id.value
            ),
            "tags": list(value.context.tags),
        },
        "created_tick": value.created_tick,
        "emotional_salience": value.emotional_salience,
        "entities": [
            {
                "entity_id": (None if item.entity_id is None else item.entity_id.value),
                "label": item.label,
                "mention_id": item.mention_id.value,
            }
            for item in value.entities
        ],
        "embedding": (
            None
            if value.embedding is None
            else {
                "model": value.embedding.model,
                "vector": list(value.embedding.vector),
                "version": value.embedding.version,
            }
        ),
        "expires_at_tick": value.expires_at_tick,
        "forgotten_at_tick": value.forgotten_at_tick,
        "last_access_tick": value.last_access_tick,
        "lineage": {
            "generation": value.lineage.generation,
            "reconstruction_id": (
                None
                if value.lineage.reconstruction_id is None
                else value.lineage.reconstruction_id.value
            ),
            "source_memory_ids": [
                item.value for item in value.lineage.source_memory_ids
            ],
            "supersedes_memory_id": (
                None
                if value.lineage.supersedes_memory_id is None
                else value.lineage.supersedes_memory_id.value
            ),
        },
        "memory_id": value.memory_id.value,
        "owner_id": value.owner_id.value,
        "provenance": {
            "kind": value.provenance.kind.value,
            "observed_source_id": (
                None
                if value.provenance.observed_source_id is None
                else value.provenance.observed_source_id.value
            ),
            "source_tick": value.provenance.source_tick,
            "speaker_id": (
                None
                if value.provenance.speaker_id is None
                else value.provenance.speaker_id.value
            ),
            **(
                {}
                if value.provenance.transmission is None
                else {
                    "transmission": {
                        "action_kind": value.provenance.transmission.action_kind,
                        "communication_id": (
                            value.provenance.transmission.communication_id
                        ),
                        "content_fingerprint": (
                            value.provenance.transmission.content_fingerprint
                        ),
                        "hop_count": value.provenance.transmission.hop_count,
                        "parent_communication_id": (
                            value.provenance.transmission.parent_communication_id
                        ),
                        "policy_version": (
                            value.provenance.transmission.policy_version
                        ),
                        "receiver_confidence": (
                            value.provenance.transmission.receiver_confidence
                        ),
                        "sender_confidence": (
                            value.provenance.transmission.sender_confidence
                        ),
                        "source_agent_chain": [
                            item.value
                            for item in value.provenance.transmission.source_agent_chain
                        ],
                        "transmission_root_id": (
                            value.provenance.transmission.transmission_root_id
                        ),
                    }
                }
            ),
        },
        "relations": [
            {
                "object": {
                    "kind": item.object.kind.value,
                    "mention_id": item.object.mention_id.value,
                },
                "predicate": item.predicate,
                "relation_id": item.relation_id.value,
                "subject": {
                    "kind": item.subject.kind.value,
                    "mention_id": item.subject.mention_id.value,
                },
            }
            for item in value.relations
        ],
        "source_tick": value.source_tick,
        "trace_version": EPISODIC_MEMORY_TRACE_VERSION,
        "world_revision": value.world_revision.value,
    }


def _decode_memory_trace(data: dict[str, Any], *, path: str) -> MemoryTrace:
    if "content" in data:
        raise DomainSerializationError("unsupported_legacy_memory_payload", path)
    _require_keys(
        data,
        {
            "access_count",
            "concepts",
            "confidence",
            "context",
            "created_tick",
            "emotional_salience",
            "entities",
            "embedding",
            "expires_at_tick",
            "forgotten_at_tick",
            "last_access_tick",
            "lineage",
            "memory_id",
            "owner_id",
            "provenance",
            "relations",
            "source_tick",
            "trace_version",
            "world_revision",
        },
        path=path,
    )
    trace_version = _int_field(data, "trace_version", path=path)
    if trace_version != EPISODIC_MEMORY_TRACE_VERSION:
        raise DomainSerializationError(
            "unsupported_trace_version", f"{path}.trace_version"
        )
    concepts_raw = data["concepts"]
    entities_raw = data["entities"]
    relations_raw = data["relations"]
    context_raw = data["context"]
    provenance_raw = data["provenance"]
    lineage_raw = data["lineage"]
    if not isinstance(concepts_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.concepts")
    if not isinstance(entities_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.entities")
    if not isinstance(relations_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.relations")
    if not isinstance(context_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.context")
    if not isinstance(provenance_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.provenance")
    if not isinstance(lineage_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.lineage")
    try:
        concepts = tuple(
            _decode_concept_mention(item, path=f"{path}.concepts[{index}]")
            for index, item in enumerate(concepts_raw)
        )
        entities = tuple(
            _decode_entity_mention(item, path=f"{path}.entities[{index}]")
            for index, item in enumerate(entities_raw)
        )
        relations = tuple(
            _decode_memory_relation(item, path=f"{path}.relations[{index}]")
            for index, item in enumerate(relations_raw)
        )
        _require_keys(context_raw, {"location_id", "tags"}, path=f"{path}.context")
        tags_raw = context_raw["tags"]
        if not isinstance(tags_raw, list):
            raise DomainSerializationError("invalid_array", f"{path}.context.tags")
        decoded_tags: list[str] = []
        for index, tag in enumerate(tags_raw):
            tag_path = f"{path}.context.tags." + str(index)
            decoded_tags.append(_str_field({"tag": tag}, "tag", path=tag_path))
        tags = tuple(decoded_tags)
        _require_keys(
            provenance_raw,
            {"kind", "observed_source_id", "source_tick", "speaker_id"},
            path=f"{path}.provenance",
            optional={"transmission"},
        )
        kind_raw = _str_field(provenance_raw, "kind", path=f"{path}.provenance")
        try:
            kind = MemorySourceKind(kind_raw)
        except ValueError as exc:
            raise DomainSerializationError(
                "invalid_enum", f"{path}.provenance.kind"
            ) from exc
        observed_raw = provenance_raw["observed_source_id"]
        observed_source_id = None
        if observed_raw is not None:
            if not isinstance(observed_raw, str):
                raise DomainSerializationError(
                    "invalid_string", f"{path}.provenance.observed_source_id"
                )
            observed_source_id = EventId(observed_raw)
        transmission = None
        if (
            "transmission" in provenance_raw
            and provenance_raw["transmission"] is not None
        ):
            transmission_raw = provenance_raw["transmission"]
            if not isinstance(transmission_raw, dict):
                raise DomainSerializationError(
                    "invalid_object", f"{path}.provenance.transmission"
                )
            transmission = _decode_communicated_transmission(
                transmission_raw, path=f"{path}.provenance.transmission"
            )
        _require_keys(
            lineage_raw,
            {"generation", "supersedes_memory_id"},
            path=f"{path}.lineage",
            optional={"source_memory_ids", "reconstruction_id"},
        )
        supersedes_raw = lineage_raw["supersedes_memory_id"]
        supersedes = None
        if supersedes_raw is not None:
            if not isinstance(supersedes_raw, str):
                raise DomainSerializationError(
                    "invalid_string", f"{path}.lineage.supersedes_memory_id"
                )
            supersedes = MemoryId(supersedes_raw)
        source_memory_ids: tuple[MemoryId, ...] = ()
        if "source_memory_ids" in lineage_raw:
            sources_raw = lineage_raw["source_memory_ids"]
            if not isinstance(sources_raw, list):
                raise DomainSerializationError(
                    "invalid_array", f"{path}.lineage.source_memory_ids"
                )
            decoded_sources: list[MemoryId] = []
            for index, item in enumerate(sources_raw):
                if not isinstance(item, str):
                    raise DomainSerializationError(
                        "invalid_string",
                        f"{path}.lineage.source_memory_ids." + str(index),
                    )
                decoded_sources.append(MemoryId(item))
            source_memory_ids = tuple(decoded_sources)
        reconstruction_id = None
        if "reconstruction_id" in lineage_raw:
            reconstruction_raw = lineage_raw["reconstruction_id"]
            if reconstruction_raw is not None:
                if not isinstance(reconstruction_raw, str):
                    raise DomainSerializationError(
                        "invalid_string", f"{path}.lineage.reconstruction_id"
                    )
                reconstruction_id = ReconstructionId(reconstruction_raw)
        expires_raw = data["expires_at_tick"]
        forgotten_raw = data["forgotten_at_tick"]
        expires_at_tick = (
            None
            if expires_raw is None
            else _int_field(data, "expires_at_tick", path=path)
        )
        forgotten_at_tick = (
            None
            if forgotten_raw is None
            else _int_field(data, "forgotten_at_tick", path=path)
        )
        embedding = _decode_memory_embedding(
            data["embedding"], path=f"{path}.embedding"
        )
        return MemoryTrace(
            memory_id=MemoryId(_str_field(data, "memory_id", path=path)),
            owner_id=AgentId(_str_field(data, "owner_id", path=path)),
            world_revision=WorldRevision(_int_field(data, "world_revision", path=path)),
            concepts=concepts,
            entities=entities,
            relations=relations,
            context=MemorySituationContext(
                location_id=_optional_entity_id(
                    context_raw["location_id"], path=f"{path}.context.location_id"
                ),
                tags=tags,
            ),
            emotional_salience=_float_field(data, "emotional_salience", path=path),
            confidence=_float_field(data, "confidence", path=path),
            provenance=MemoryProvenance(
                kind=kind,
                source_tick=_int_field(
                    provenance_raw, "source_tick", path=f"{path}.provenance"
                ),
                observed_source_id=observed_source_id,
                speaker_id=_optional_entity_id(
                    provenance_raw["speaker_id"],
                    path=f"{path}.provenance.speaker_id",
                ),
                transmission=transmission,
            ),
            created_tick=_int_field(data, "created_tick", path=path),
            source_tick=_int_field(data, "source_tick", path=path),
            last_access_tick=_int_field(data, "last_access_tick", path=path),
            access_count=_int_field(data, "access_count", path=path),
            expires_at_tick=expires_at_tick,
            forgotten_at_tick=forgotten_at_tick,
            lineage=MemoryLineage(
                supersedes_memory_id=supersedes,
                generation=_int_field(
                    lineage_raw, "generation", path=f"{path}.lineage"
                ),
                source_memory_ids=source_memory_ids,
                reconstruction_id=reconstruction_id,
            ),
            embedding=embedding,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _decode_memory_embedding(raw: object, *, path: str) -> MemoryEmbedding | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise DomainSerializationError("invalid_object", path)
    _require_keys(raw, {"model", "vector", "version"}, path=path)
    vector_raw = raw["vector"]
    if not isinstance(vector_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.vector")
    vector: list[float] = []
    for index, item in enumerate(vector_raw):
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise DomainSerializationError(
                "invalid_float", f"{path}.vector." + str(index)
            )
        number = float(item)
        if not math.isfinite(number):
            raise DomainSerializationError(
                "non_finite_float", f"{path}.vector." + str(index)
            )
        vector.append(0.0 if number == 0.0 else number)
    return MemoryEmbedding(
        vector=tuple(vector),
        model=_str_field(raw, "model", path=path),
        version=_str_field(raw, "version", path=path),
    )


def _decode_reconstructed_memory(
    data: dict[str, Any], *, path: str
) -> ReconstructedMemory:
    _require_keys(
        data,
        {
            "concepts",
            "confidence",
            "context",
            "emotional_salience",
            "entities",
            "fallback_used",
            "generation",
            "narrative",
            "owner_id",
            "policy_id",
            "policy_version",
            "prompt_version",
            "reconstructed_at_tick",
            "reconstruction_id",
            "relations",
            "schema_version",
            "source_memory_ids",
            "used_provider",
        },
        path=path,
    )
    concepts_raw = data["concepts"]
    entities_raw = data["entities"]
    relations_raw = data["relations"]
    context_raw = data["context"]
    sources_raw = data["source_memory_ids"]
    if not isinstance(concepts_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.concepts")
    if not isinstance(entities_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.entities")
    if not isinstance(relations_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.relations")
    if not isinstance(context_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.context")
    if not isinstance(sources_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.source_memory_ids")
    try:
        _require_keys(context_raw, {"location_id", "tags"}, path=f"{path}.context")
        tags_raw = context_raw["tags"]
        if not isinstance(tags_raw, list):
            raise DomainSerializationError("invalid_array", f"{path}.context.tags")
        tags = tuple(
            _str_field({"tag": tag}, "tag", path=f"{path}.context.tags." + str(index))
            for index, tag in enumerate(tags_raw)
        )
        decoded_sources: list[MemoryId] = []
        for index, item in enumerate(sources_raw):
            if not isinstance(item, str):
                raise DomainSerializationError(
                    "invalid_string", f"{path}.source_memory_ids." + str(index)
                )
            decoded_sources.append(MemoryId(item))
        return ReconstructedMemory(
            reconstruction_id=ReconstructionId(
                _str_field(data, "reconstruction_id", path=path)
            ),
            owner_id=AgentId(_str_field(data, "owner_id", path=path)),
            narrative=_str_field(data, "narrative", path=path),
            concepts=tuple(
                _decode_concept_mention(item, path=f"{path}.concepts[{index}]")
                for index, item in enumerate(concepts_raw)
            ),
            entities=tuple(
                _decode_entity_mention(item, path=f"{path}.entities[{index}]")
                for index, item in enumerate(entities_raw)
            ),
            relations=tuple(
                _decode_memory_relation(item, path=f"{path}.relations[{index}]")
                for index, item in enumerate(relations_raw)
            ),
            context=MemorySituationContext(
                location_id=_optional_entity_id(
                    context_raw["location_id"], path=f"{path}.context.location_id"
                ),
                tags=tags,
            ),
            confidence=_float_field(data, "confidence", path=path),
            emotional_salience=_float_field(data, "emotional_salience", path=path),
            source_memory_ids=tuple(decoded_sources),
            generation=_int_field(data, "generation", path=path),
            reconstructed_at_tick=_int_field(data, "reconstructed_at_tick", path=path),
            policy_id=_str_field(data, "policy_id", path=path),
            policy_version=_str_field(data, "policy_version", path=path),
            used_provider=_bool_field(data, "used_provider", path=path),
            fallback_used=_bool_field(data, "fallback_used", path=path),
            prompt_version=_optional_str(data, "prompt_version", path=path),
            schema_version=_optional_str(data, "schema_version", path=path),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _decode_reconstruction_record(
    data: dict[str, Any], *, path: str
) -> ReconstructionRecord:
    _require_keys(
        data,
        {
            "created_tick",
            "fallback_used",
            "owner_id",
            "policy_id",
            "policy_version",
            "prompt_version",
            "reconstructed",
            "reconstruction_id",
            "run_id",
            "schema_version",
            "source_memory_ids",
            "used_provider",
        },
        path=path,
    )
    reconstructed_raw = data["reconstructed"]
    sources_raw = data["source_memory_ids"]
    if not isinstance(reconstructed_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.reconstructed")
    if not isinstance(sources_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.source_memory_ids")
    try:
        decoded_sources: list[MemoryId] = []
        for index, item in enumerate(sources_raw):
            if not isinstance(item, str):
                raise DomainSerializationError(
                    "invalid_string", f"{path}.source_memory_ids." + str(index)
                )
            decoded_sources.append(MemoryId(item))
        return ReconstructionRecord(
            reconstruction_id=ReconstructionId(
                _str_field(data, "reconstruction_id", path=path)
            ),
            run_id=MemoryRunId(_str_field(data, "run_id", path=path)),
            owner_id=AgentId(_str_field(data, "owner_id", path=path)),
            source_memory_ids=tuple(decoded_sources),
            reconstructed=_decode_reconstructed_memory(
                reconstructed_raw, path=f"{path}.reconstructed"
            ),
            created_tick=_int_field(data, "created_tick", path=path),
            policy_id=_str_field(data, "policy_id", path=path),
            policy_version=_str_field(data, "policy_version", path=path),
            used_provider=_bool_field(data, "used_provider", path=path),
            fallback_used=_bool_field(data, "fallback_used", path=path),
            prompt_version=_optional_str(data, "prompt_version", path=path),
            schema_version=_optional_str(data, "schema_version", path=path),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _bool_field(data: Mapping[str, Any], key: str, *, path: str) -> bool:
    value = data[key]
    if type(value) is not bool:
        raise DomainSerializationError("invalid_bool", f"{path}.{key}")
    return value


def _decode_concept_mention(raw: object, *, path: str) -> ConceptMention:
    if not isinstance(raw, dict):
        raise DomainSerializationError("invalid_object", path)
    _require_keys(raw, {"concept", "mention_id"}, path=path)
    return ConceptMention(
        mention_id=MentionId(_str_field(raw, "mention_id", path=path)),
        concept=_str_field(raw, "concept", path=path),
    )


def _decode_entity_mention(raw: object, *, path: str) -> EntityMention:
    if not isinstance(raw, dict):
        raise DomainSerializationError("invalid_object", path)
    _require_keys(raw, {"entity_id", "label", "mention_id"}, path=path)
    return EntityMention(
        mention_id=MentionId(_str_field(raw, "mention_id", path=path)),
        label=_str_field(raw, "label", path=path),
        entity_id=_optional_entity_id(raw["entity_id"], path=f"{path}.entity_id"),
    )


def _decode_relation_endpoint(raw: object, *, path: str) -> RelationEndpoint:
    if not isinstance(raw, dict):
        raise DomainSerializationError("invalid_object", path)
    _require_keys(raw, {"kind", "mention_id"}, path=path)
    kind_raw = _str_field(raw, "kind", path=path)
    try:
        kind = RelationEndpointKind(kind_raw)
    except ValueError as exc:
        raise DomainSerializationError("invalid_enum", f"{path}.kind") from exc
    return RelationEndpoint(
        kind=kind,
        mention_id=MentionId(_str_field(raw, "mention_id", path=path)),
    )


def _decode_memory_relation(raw: object, *, path: str) -> MemoryRelation:
    if not isinstance(raw, dict):
        raise DomainSerializationError("invalid_object", path)
    _require_keys(raw, {"object", "predicate", "relation_id", "subject"}, path=path)
    return MemoryRelation(
        relation_id=MentionId(_str_field(raw, "relation_id", path=path)),
        predicate=_str_field(raw, "predicate", path=path),
        subject=_decode_relation_endpoint(raw["subject"], path=f"{path}.subject"),
        object=_decode_relation_endpoint(raw["object"], path=f"{path}.object"),
    )


def _encode_belief(value: Belief) -> dict[str, Any]:
    return {
        "belief_id": value.belief_id.value,
        "confidence": value.confidence,
        "evidence_memory_ids": [item.value for item in value.evidence_memory_ids],
        "owner_id": value.owner_id.value,
        "proposition": value.proposition,
    }


def _decode_belief(data: dict[str, Any], *, path: str) -> Belief:
    _require_keys(
        data,
        {
            "belief_id",
            "owner_id",
            "proposition",
            "confidence",
            "evidence_memory_ids",
        },
        path=path,
    )
    evidence_raw = data["evidence_memory_ids"]
    if not isinstance(evidence_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.evidence_memory_ids")
    try:
        evidence = tuple(
            MemoryId(_require_list_str(item, path=f"{path}.evidence_memory_ids[{i}]"))
            for i, item in enumerate(evidence_raw)
        )
        return Belief(
            belief_id=BeliefId(_str_field(data, "belief_id", path=path)),
            owner_id=AgentId(_str_field(data, "owner_id", path=path)),
            proposition=_str_field(data, "proposition", path=path),
            confidence=_float_field(data, "confidence", path=path),
            evidence_memory_ids=evidence,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_relationship(value: Relationship) -> dict[str, Any]:
    return {
        "affinity": value.affinity,
        "kind": value.kind,
        "relationship_id": value.relationship_id.value,
        "source_id": value.source_id.value,
        "target_id": value.target_id.value,
    }


def _decode_relationship(data: dict[str, Any], *, path: str) -> Relationship:
    _require_keys(
        data,
        {"relationship_id", "source_id", "target_id", "kind", "affinity"},
        path=path,
    )
    try:
        return Relationship(
            relationship_id=RelationshipId(
                _str_field(data, "relationship_id", path=path)
            ),
            source_id=AgentId(_str_field(data, "source_id", path=path)),
            target_id=AgentId(_str_field(data, "target_id", path=path)),
            kind=_str_field(data, "kind", path=path),
            affinity=_float_field(data, "affinity", path=path),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_envelope(value: CommunicationEnvelope) -> dict[str, Any]:
    return {
        "envelope_id": value.envelope_id.value,
        "payload": _encode_content(dict(value.payload), path="$.payload"),
        "recipient_id": value.recipient_id.value,
        "sender_id": value.sender_id.value,
    }


def _decode_envelope(data: dict[str, Any], *, path: str) -> CommunicationEnvelope:
    _require_keys(
        data, {"envelope_id", "sender_id", "recipient_id", "payload"}, path=path
    )
    payload = data["payload"]
    if not isinstance(payload, dict):
        raise DomainSerializationError("invalid_object", f"{path}.payload")
    try:
        return CommunicationEnvelope(
            envelope_id=EnvelopeId(_str_field(data, "envelope_id", path=path)),
            sender_id=AgentId(_str_field(data, "sender_id", path=path)),
            recipient_id=AgentId(_str_field(data, "recipient_id", path=path)),
            payload=_decode_content(payload, path=f"{path}.payload"),  # type: ignore[arg-type]
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_command(value: object, *, wire_schema: int = 1) -> dict[str, Any]:
    match value:
        case Move(destination_id=destination_id):
            return {"destination_id": destination_id.value}
        case Search(target_id=target_id):
            return {
                "target_id": None if target_id is None else target_id.value,
            }
        case Take(item_id=item_id) | Drop(item_id=item_id) | Eat(item_id=item_id):
            return {"item_id": item_id.value}
        case Give(recipient_id=recipient_id, item_id=item_id):
            return {
                "item_id": item_id.value,
                "recipient_id": recipient_id.value,
            }
        case Drink(source_id=source_id):
            return {"source_id": source_id.value}
        case Sleep() | Wait():
            return {}
        case (
            Talk(recipient_id=recipient_id, utterance=utterance)
            | Ask(recipient_id=recipient_id, utterance=utterance)
            | Tell(recipient_id=recipient_id, utterance=utterance)
        ):
            return {
                "recipient_id": recipient_id.value,
                "utterance": _encode_structured_utterance(utterance),
            }
        case Help(target_id=target_id) | Attack(target_id=target_id):
            return {"target_id": target_id.value}
        case Feed(target_id=target_id, item_id=item_id):
            return {"target_id": target_id.value, "item_id": item_id.value}
        case Transport(target_id=target_id, destination_id=destination_id):
            return {
                "target_id": target_id.value,
                "destination_id": destination_id.value,
            }
        case Flee(threat_id=threat_id):
            return {"threat_id": None if threat_id is None else threat_id.value}
        case Harvest(recipe_id=recipe_id, resource_id=resource_id):
            return {
                "recipe_id": recipe_id.value,
                "resource_id": resource_id.value,
            }
        case Craft(recipe_id=recipe_id) | Build(recipe_id=recipe_id):
            return {"recipe_id": recipe_id.value}
        case Repair(recipe_id=recipe_id, structure_id=structure_id):
            return {
                "recipe_id": recipe_id.value,
                "structure_id": structure_id.value,
            }
        case Store(recipe_id=recipe_id, item_id=item_id):
            return {"item_id": item_id.value, "recipe_id": recipe_id.value}
        case Inscribe(kind=kind, content=content, hold=hold, record_genre=record_genre):
            return {
                "content": _encode_artifact_content(content),
                "hold": hold,
                "kind": kind.value,
                "record_genre": (None if record_genre is None else record_genre.value),
            }
        case Amend(artifact_id=artifact_id, content=content):
            return {
                "artifact_id": artifact_id.value,
                "content": _encode_artifact_content(content),
            }
        case Erase(artifact_id=artifact_id):
            return {"artifact_id": artifact_id.value}
        case TransferArtifact(
            artifact_id=artifact_id,
            mode=mode,
            recipient_id=recipient_id,
        ):
            return {
                "artifact_id": artifact_id.value,
                "mode": mode,
                "recipient_id": (None if recipient_id is None else recipient_id.value),
            }
        case CopyRecord(
            artifact_id=artifact_id,
            hold=hold,
            fidelity_override=fidelity_override,
        ):
            return {
                "artifact_id": artifact_id.value,
                "fidelity_override": fidelity_override,
                "hold": hold,
            }
        case AnnotateRecord(artifact_id=artifact_id, content=content):
            return {
                "artifact_id": artifact_id.value,
                "content": _encode_artifact_content(content),
            }
        case DamageRecord(artifact_id=artifact_id, mode=mode):
            return {
                "artifact_id": artifact_id.value,
                "mode": mode,
            }
        case EstablishRepository(
            location_id=location_id,
            access_mode=access_mode,
            structure_id=structure_id,
        ):
            return {
                "access_mode": access_mode,
                "location_id": location_id.value,
                "structure_id": (None if structure_id is None else structure_id.value),
            }
        case DepositRecord(repository_id=repository_id, artifact_id=artifact_id):
            return {
                "artifact_id": artifact_id.value,
                "repository_id": repository_id.value,
            }
        case RetrieveRecord(
            repository_id=repository_id,
            artifact_id=artifact_id,
            hold=hold,
        ):
            return {
                "artifact_id": artifact_id.value,
                "hold": hold,
                "repository_id": repository_id.value,
            }
        case MaintainRepository(repository_id=repository_id, mode=mode):
            return {
                "mode": mode,
                "repository_id": repository_id.value,
            }
        case IndexRepository(repository_id=repository_id, entries=entries):
            return {
                "entries": [dict(entry) for entry in entries],
                "repository_id": repository_id.value,
            }
        case AssertPossessionClaim(
            decedent_id=decedent_id, doctrine=doctrine, item_id=item_id
        ):
            payload: dict[str, Any] = {
                "decedent_id": decedent_id.value,
                "doctrine": doctrine,
            }
            if item_id is not None:
                payload["item_id"] = item_id.value
            return payload
        case DeclareCommitment(
            counterparty_id=counterparty_id,
            commitment_kind=commitment_kind,
            act=act,
            owed_by=owed_by,
            service=service,
            quantity=quantity,
            due_kind=due_kind,
            item_kind=item_kind,
            due_tick=due_tick,
            now_item_kind=now_item_kind,
        ):
            payload = {
                "act": act,
                "commitment_kind": commitment_kind,
                "counterparty_id": counterparty_id.value,
                "due_kind": due_kind,
                "owed_by": owed_by,
                "quantity": quantity,
                "service": service,
            }
            if item_kind is not None:
                payload["item_kind"] = item_kind.value
            if due_tick is not None:
                payload["due_tick"] = due_tick
            if now_item_kind is not None:
                payload["now_item_kind"] = now_item_kind.value
            return payload
        case StartCollectiveProject(
            project_kind=project_kind, target_location_id=target_location_id
        ):
            payload = {"project_kind": project_kind}
            if target_location_id is not None:
                payload["target_location_id"] = target_location_id.value
            return payload
        case ContributeCollectiveProject(project_id=project_id, item_id=item_id):
            payload = {"project_id": project_id.value}
            if item_id is not None:
                payload["item_id"] = item_id.value
            return payload
        case NegotiateExchange(
            counterparty_id=counterparty_id,
            act=act,
            give_item_ids=give_item_ids,
            take_item_ids=take_item_ids,
        ):
            return {
                "act": act,
                "counterparty_id": counterparty_id.value,
                "give_item_ids": [item.value for item in give_item_ids],
                "take_item_ids": [item.value for item in take_item_ids],
            }
        case Experiment(
            operator=operator,
            operand_a_id=operand_a_id,
            process_token=process_token,
            operand_b_id=operand_b_id,
            hypothesis_id=hypothesis_id,
        ):
            payload = {
                "hypothesis_id": hypothesis_id,
                "operand_a_id": operand_a_id.value,
                "operator": operator.value,
                "process_token": process_token.value,
            }
            if operand_b_id is not None:
                payload["operand_b_id"] = operand_b_id.value
            return payload
        case Measure(
            instrument_id=instrument_id,
            target_id=target_id,
            quantity=quantity,
        ):
            return {
                "instrument_id": instrument_id.value,
                "quantity": quantity.value,
                "target_id": target_id.value,
            }
        case CalibrateInstrument(
            instrument_id=instrument_id, reference_id=reference_id
        ):
            return {
                "instrument_id": instrument_id.value,
                "reference_id": reference_id.value,
            }
        case _:
            raise DomainSerializationError("unsupported_type", "$")


def _encode_artifact_content(value: ArtifactContent) -> dict[str, Any]:
    return {
        "marks": list(value.marks),
        "relations": [
            {
                "object": relation.object,
                "predicate": relation.predicate,
                "subject": relation.subject,
            }
            for relation in value.relations
        ],
    }


def _decode_artifact_content(data: object, *, path: str) -> ArtifactContent:
    if not isinstance(data, dict):
        raise DomainSerializationError("invalid_object", path)
    _require_keys(data, {"marks", "relations"}, path=path)
    marks_raw = data["marks"]
    relations_raw = data["relations"]
    if not isinstance(marks_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.marks")
    if not isinstance(relations_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.relations")
    marks: list[str] = []
    for index, item in enumerate(marks_raw):
        if not isinstance(item, str):
            raise DomainSerializationError("invalid_string", f"{path}.marks[{index}]")
        marks.append(item)
    relations: list[ArtifactRelation] = []
    for index, item in enumerate(relations_raw):
        item_path = f"{path}.relations[{index}]"
        if not isinstance(item, dict):
            raise DomainSerializationError("invalid_object", item_path)
        _require_keys(item, {"subject", "predicate", "object"}, path=item_path)
        relations.append(
            ArtifactRelation(
                subject=_str_field(item, "subject", path=item_path),
                predicate=_str_field(item, "predicate", path=item_path),
                object=_str_field(item, "object", path=item_path),
            )
        )
    return ArtifactContent(marks=tuple(marks), relations=tuple(relations))


def _decode_command(
    tag: str, data: dict[str, Any], *, path: str, wire_schema: int = 1
) -> object:
    try:
        if tag == "move":
            _require_keys(data, {"destination_id"}, path=path)
            return Move(EntityId(_str_field(data, "destination_id", path=path)))
        if tag == "search":
            _require_keys(data, {"target_id"}, path=path)
            target = _optional_str(data, "target_id", path=path)
            return Search(None if target is None else EntityId(target))
        if tag == "take":
            _require_keys(data, {"item_id"}, path=path)
            return Take(EntityId(_str_field(data, "item_id", path=path)))
        if tag == "drop":
            _require_keys(data, {"item_id"}, path=path)
            return Drop(EntityId(_str_field(data, "item_id", path=path)))
        if tag == "give":
            _require_keys(data, {"recipient_id", "item_id"}, path=path)
            return Give(
                EntityId(_str_field(data, "recipient_id", path=path)),
                EntityId(_str_field(data, "item_id", path=path)),
            )
        if tag == "eat":
            _require_keys(data, {"item_id"}, path=path)
            return Eat(EntityId(_str_field(data, "item_id", path=path)))
        if tag == "drink":
            _require_keys(data, {"source_id"}, path=path)
            return Drink(EntityId(_str_field(data, "source_id", path=path)))
        if tag == "sleep":
            _require_keys(data, set(), path=path)
            return Sleep()
        if tag == "talk":
            return Talk(
                EntityId(_str_field(data, "recipient_id", path=path)),
                _decode_command_utterance(data, path=path),
            )
        if tag == "ask":
            return Ask(
                EntityId(_str_field(data, "recipient_id", path=path)),
                _decode_command_utterance(data, path=path),
            )
        if tag == "tell":
            return Tell(
                EntityId(_str_field(data, "recipient_id", path=path)),
                _decode_command_utterance(data, path=path),
            )
        if tag == "help":
            _require_keys(data, {"target_id"}, path=path)
            return Help(EntityId(_str_field(data, "target_id", path=path)))
        if tag == "feed":
            _require_keys(data, {"target_id", "item_id"}, path=path)
            return Feed(
                EntityId(_str_field(data, "target_id", path=path)),
                EntityId(_str_field(data, "item_id", path=path)),
            )
        if tag == "transport":
            _require_keys(data, {"target_id", "destination_id"}, path=path)
            return Transport(
                EntityId(_str_field(data, "target_id", path=path)),
                EntityId(_str_field(data, "destination_id", path=path)),
            )
        if tag == "attack":
            _require_keys(data, {"target_id"}, path=path)
            return Attack(EntityId(_str_field(data, "target_id", path=path)))
        if tag == "flee":
            _require_keys(data, {"threat_id"}, path=path)
            threat = _optional_str(data, "threat_id", path=path)
            return Flee(None if threat is None else EntityId(threat))
        if tag == "wait":
            _require_keys(data, set(), path=path)
            return Wait()
        if tag == "harvest":
            _require_keys(data, {"recipe_id", "resource_id"}, path=path)
            return Harvest(
                RecipeId(_str_field(data, "recipe_id", path=path)),
                EntityId(_str_field(data, "resource_id", path=path)),
            )
        if tag == "craft":
            _require_keys(data, {"recipe_id"}, path=path)
            return Craft(RecipeId(_str_field(data, "recipe_id", path=path)))
        if tag == "build":
            _require_keys(data, {"recipe_id"}, path=path)
            return Build(RecipeId(_str_field(data, "recipe_id", path=path)))
        if tag == "repair":
            _require_keys(data, {"recipe_id", "structure_id"}, path=path)
            return Repair(
                RecipeId(_str_field(data, "recipe_id", path=path)),
                EntityId(_str_field(data, "structure_id", path=path)),
            )
        if tag == "store":
            _require_keys(data, {"recipe_id", "item_id"}, path=path)
            return Store(
                RecipeId(_str_field(data, "recipe_id", path=path)),
                EntityId(_str_field(data, "item_id", path=path)),
            )
        if tag == "inscribe":
            _require_keys(
                data,
                {"content", "hold", "kind"},
                path=path,
                optional={"record_genre"},
            )
            hold = data["hold"]
            if type(hold) is not bool:
                raise DomainSerializationError("invalid_bool", f"{path}.hold")
            genre_raw = data.get("record_genre")
            if genre_raw is None:
                record_genre = None
            elif type(genre_raw) is not str:
                raise DomainSerializationError("invalid_string", f"{path}.record_genre")
            else:
                record_genre = DurableRecordGenre(genre_raw)
            return Inscribe(
                ArtifactKind(_str_field(data, "kind", path=path)),
                _decode_artifact_content(data["content"], path=f"{path}.content"),
                hold,
                record_genre,
            )
        if tag == "amend":
            _require_keys(data, {"artifact_id", "content"}, path=path)
            return Amend(
                EntityId(_str_field(data, "artifact_id", path=path)),
                _decode_artifact_content(data["content"], path=f"{path}.content"),
            )
        if tag == "erase":
            _require_keys(data, {"artifact_id"}, path=path)
            return Erase(EntityId(_str_field(data, "artifact_id", path=path)))
        if tag == "transfer_artifact":
            _require_keys(data, {"artifact_id", "mode", "recipient_id"}, path=path)
            recipient = _optional_str(data, "recipient_id", path=path)
            return TransferArtifact(
                EntityId(_str_field(data, "artifact_id", path=path)),
                _str_field(data, "mode", path=path),  # type: ignore[arg-type]
                None if recipient is None else EntityId(recipient),
            )
        if tag == "copy_record":
            _require_keys(data, {"artifact_id", "hold", "fidelity_override"}, path=path)
            hold = data["hold"]
            if type(hold) is not bool:
                raise DomainSerializationError("invalid_bool", f"{path}.hold")
            fidelity = data["fidelity_override"]
            if fidelity is not None and type(fidelity) is not str:
                raise DomainSerializationError(
                    "invalid_string", f"{path}.fidelity_override"
                )
            return CopyRecord(
                EntityId(_str_field(data, "artifact_id", path=path)),
                hold,
                fidelity,
            )
        if tag == "annotate_record":
            _require_keys(data, {"artifact_id", "content"}, path=path)
            return AnnotateRecord(
                EntityId(_str_field(data, "artifact_id", path=path)),
                _decode_artifact_content(data["content"], path=f"{path}.content"),
            )
        if tag == "damage_record":
            _require_keys(data, {"artifact_id", "mode"}, path=path)
            return DamageRecord(
                EntityId(_str_field(data, "artifact_id", path=path)),
                _str_field(data, "mode", path=path),  # type: ignore[arg-type]
            )
        if tag == "establish_repository":
            _require_keys(
                data, {"location_id", "access_mode", "structure_id"}, path=path
            )
            structure = data["structure_id"]
            if structure is not None and type(structure) is not str:
                raise DomainSerializationError("invalid_string", f"{path}.structure_id")
            access = data["access_mode"]
            if access is not None and type(access) is not str:
                raise DomainSerializationError("invalid_string", f"{path}.access_mode")
            return EstablishRepository(
                EntityId(_str_field(data, "location_id", path=path)),
                access,
                None if structure is None else EntityId(structure),
            )
        if tag == "deposit_record":
            _require_keys(data, {"repository_id", "artifact_id"}, path=path)
            return DepositRecord(
                EntityId(_str_field(data, "repository_id", path=path)),
                EntityId(_str_field(data, "artifact_id", path=path)),
            )
        if tag == "retrieve_record":
            _require_keys(data, {"repository_id", "artifact_id", "hold"}, path=path)
            hold = data["hold"]
            if type(hold) is not bool:
                raise DomainSerializationError("invalid_bool", f"{path}.hold")
            return RetrieveRecord(
                EntityId(_str_field(data, "repository_id", path=path)),
                EntityId(_str_field(data, "artifact_id", path=path)),
                hold,
            )
        if tag == "maintain_repository":
            _require_keys(data, {"repository_id", "mode"}, path=path)
            return MaintainRepository(
                EntityId(_str_field(data, "repository_id", path=path)),
                _str_field(data, "mode", path=path),  # type: ignore[arg-type]
            )
        if tag == "index_repository":
            _require_keys(data, {"repository_id", "entries"}, path=path)
            entries_raw = data["entries"]
            if not isinstance(entries_raw, list):
                raise DomainSerializationError("invalid_array", f"{path}.entries")
            entries: list[dict[str, object]] = []
            for index, item in enumerate(entries_raw):
                if not isinstance(item, dict):
                    raise DomainSerializationError(
                        "invalid_object", f"{path}.entries[{index}]"
                    )
                entries.append(dict(item))
            return IndexRepository(
                EntityId(_str_field(data, "repository_id", path=path)),
                tuple(entries),
            )
        if tag == "declare_commitment":
            from world.values import ItemKind

            _require_keys(
                data,
                {
                    "act",
                    "commitment_kind",
                    "counterparty_id",
                    "due_kind",
                    "owed_by",
                    "quantity",
                    "service",
                },
                path=path,
                optional={"due_tick", "item_kind", "now_item_kind"},
            )
            item_raw = data.get("item_kind")
            now_raw = data.get("now_item_kind")
            due_raw = data.get("due_tick")
            return DeclareCommitment(
                EntityId(_str_field(data, "counterparty_id", path=path)),
                _str_field(data, "commitment_kind", path=path),
                _str_field(data, "act", path=path),
                _str_field(data, "owed_by", path=path),
                _str_field(data, "service", path=path),
                _int_field(data, "quantity", path=path),
                _str_field(data, "due_kind", path=path),
                None if item_raw is None else ItemKind(item_raw),
                None if due_raw is None else _int_field(data, "due_tick", path=path),
                None if now_raw is None else ItemKind(now_raw),
            )
        if tag == "start_collective_project":
            _require_keys(
                data, {"project_kind"}, path=path, optional={"target_location_id"}
            )
            target_raw = data.get("target_location_id")
            return StartCollectiveProject(
                _str_field(data, "project_kind", path=path),
                None
                if target_raw is None
                else EntityId(_str_field(data, "target_location_id", path=path)),
            )
        if tag == "contribute_collective_project":
            _require_keys(data, {"project_id"}, path=path, optional={"item_id"})
            item_raw = data.get("item_id")
            return ContributeCollectiveProject(
                EntityId(_str_field(data, "project_id", path=path)),
                None
                if item_raw is None
                else EntityId(_str_field(data, "item_id", path=path)),
            )
        if tag == "negotiate_exchange":
            _require_keys(
                data,
                {"act", "counterparty_id", "give_item_ids", "take_item_ids"},
                path=path,
            )
            return NegotiateExchange(
                EntityId(_str_field(data, "counterparty_id", path=path)),
                _str_field(data, "act", path=path),
                _decode_id_tuple(data, "give_item_ids", path=path),
                _decode_id_tuple(data, "take_item_ids", path=path),
            )
        if tag == "assert_possession_claim":
            _require_keys(
                data,
                {"decedent_id", "doctrine"},
                path=path,
                optional={"item_id"},
            )
            item_raw = data.get("item_id")
            return AssertPossessionClaim(
                EntityId(_str_field(data, "decedent_id", path=path)),
                _str_field(data, "doctrine", path=path),
                None
                if item_raw is None
                else EntityId(_str_field(data, "item_id", path=path)),
            )
        if tag == "experiment":
            from world.experimentation import ExperimentOperator, ExperimentProcessToken

            _require_keys(
                data,
                {"operator", "operand_a_id", "process_token", "hypothesis_id"},
                path=path,
                optional={"operand_b_id"},
            )
            operand_b = (
                _optional_str(data, "operand_b_id", path=path)
                if "operand_b_id" in data
                else None
            )
            return Experiment(
                operator=ExperimentOperator(_str_field(data, "operator", path=path)),
                operand_a_id=EntityId(_str_field(data, "operand_a_id", path=path)),
                process_token=ExperimentProcessToken(
                    _str_field(data, "process_token", path=path)
                ),
                operand_b_id=None if operand_b is None else EntityId(operand_b),
                hypothesis_id=_str_field(data, "hypothesis_id", path=path),
            )
        if tag in {"measure", "calibrate_instrument"}:
            if wire_schema != 2:
                raise DomainSerializationError("unsupported_schema_version", path)
            if tag == "measure":
                _require_keys(
                    data,
                    {"instrument_id", "quantity", "target_id"},
                    path=path,
                )
                from world.measurement import MeasurementQuantity

                return Measure(
                    EntityId(_str_field(data, "instrument_id", path=path)),
                    EntityId(_str_field(data, "target_id", path=path)),
                    MeasurementQuantity(_str_field(data, "quantity", path=path)),
                )
            _require_keys(data, {"instrument_id", "reference_id"}, path=path)
            return CalibrateInstrument(
                EntityId(_str_field(data, "instrument_id", path=path)),
                EntityId(_str_field(data, "reference_id", path=path)),
            )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc
    raise DomainSerializationError("unknown_type", "$.type")


def _encode_proposal(value: ActionProposal, *, wire_schema: int = 1) -> dict[str, Any]:
    command_tag, command_data = (
        agent_command_tag(value.command),
        _encode_command(value.command, wire_schema=wire_schema),
    )
    return {
        "command": {"data": command_data, "type": command_tag},
        "proposal_id": value.proposal_id.value,
    }


def _decode_proposal(
    data: dict[str, Any], *, path: str, wire_schema: int = 1
) -> ActionProposal:
    _require_keys(data, {"proposal_id", "command"}, path=path)
    command_obj = data["command"]
    if not isinstance(command_obj, dict) or set(command_obj) != {"type", "data"}:
        raise DomainSerializationError("invalid_object", f"{path}.command")
    tag = command_obj["type"]
    command_data = command_obj["data"]
    if not isinstance(tag, str) or not isinstance(command_data, dict):
        raise DomainSerializationError("invalid_object", f"{path}.command")
    try:
        command = _decode_command(
            tag, command_data, path=f"{path}.command.data", wire_schema=wire_schema
        )
        return ActionProposal(
            proposal_id=ProposalId(_str_field(data, "proposal_id", path=path)),
            command=require_agent_command(command),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _optional_season(data: Mapping[str, Any], *, path: str) -> Season | None:
    if "season" not in data:
        return None
    raw = data["season"]
    if not isinstance(raw, str):
        raise DomainSerializationError("invalid_enum", f"{path}.season")
    return Season(raw)


def _optional_temperature_band(
    data: Mapping[str, Any], *, path: str
) -> TemperatureBand | None:
    if "temperature_band" not in data:
        return None
    raw = data["temperature_band"]
    if not isinstance(raw, str):
        raise DomainSerializationError("invalid_enum", f"{path}.temperature_band")
    return TemperatureBand(raw)


def _optional_hazard_kinds(
    data: Mapping[str, Any], *, path: str
) -> tuple[HazardKind, ...] | None:
    if "hazard_kinds" not in data:
        return None
    raw = data["hazard_kinds"]
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise DomainSerializationError("invalid_enum", f"{path}.hazard_kinds")
    return tuple(HazardKind(item) for item in raw)


def _encode_observation(value: Observation, *, wire_schema: int = 1) -> dict[str, Any]:
    encoded: dict[str, Any] = {
        "communications": [
            _encode_observed_communication(item) for item in value.communications
        ],
        "day_phase": None if value.day_phase is None else value.day_phase.value,
        "exits": [_encode_visible_exit(item) for item in value.exits],
        "hour": value.hour,
        "items": [
            _encode_observed_item(item, wire_schema=wire_schema) for item in value.items
        ],
        "locations": [_encode_observed_location(item) for item in value.locations],
        "observer_id": value.observer_id.value,
        "occurrences": [
            _encode_observed_occurrence(item) for item in value.occurrences
        ],
        "resources": [_encode_observed_resource(item) for item in value.resources],
        "structures": [_encode_observed_structure(item) for item in value.structures],
        "artifacts": [_encode_observed_artifact(item) for item in value.artifacts],
        "revision": value.revision.value,
        "self_body": None
        if value.self_body is None
        else _encode_observed_self(value.self_body),
        "tick": value.tick,
        "visibility": value.visibility,
        "visible_bodies": [_encode_visible_body(item) for item in value.visible_bodies],
        "weather_condition": (
            None if value.weather_condition is None else value.weather_condition.value
        ),
        "world_id": value.world_id.value,
    }
    if value.repositories:
        encoded["repositories"] = [
            _encode_observed_repository(item) for item in value.repositories
        ]
    if value.collective_projects:
        encoded["collective_projects"] = [
            _encode_observed_collective_project(item)
            for item in value.collective_projects
        ]
    else:
        _LOG.debug("collective_projects_observation_omitted reason=empty")
    if value.season is not None:
        encoded["season"] = value.season.value
    if value.temperature_band is not None:
        encoded["temperature_band"] = value.temperature_band.value
    if value.hazard_kinds is not None:
        encoded["hazard_kinds"] = [kind.value for kind in value.hazard_kinds]
    if value.exchange_visible_holdings is not None:
        encoded["exchange_visible_holdings"] = [
            {
                "body_id": item.body_id.value,
                "item_id": item.item_id.value,
                "kind": item.kind.value,
                "load": item.load.value,
            }
            for item in value.exchange_visible_holdings
        ]
    if value.regional_context is not None:
        encoded["regional_context"] = _encode_observed_regional_context(
            value.regional_context
        )
    return encoded


def _decode_observation(
    data: dict[str, Any], *, path: str, wire_schema: int = 1
) -> Observation:
    _require_keys(
        data,
        {
            "world_id",
            "observer_id",
            "revision",
            "tick",
            "self_body",
            "locations",
            "items",
            "resources",
            "exits",
            "visible_bodies",
            "occurrences",
            "communications",
            "hour",
            "day_phase",
            "visibility",
            "weather_condition",
        },
        path=path,
        optional={
            "structures",
            "artifacts",
            "repositories",
            "collective_projects",
            "season",
            "temperature_band",
            "hazard_kinds",
            "exchange_visible_holdings",
            "regional_context",
        },
    )
    self_body_raw = data["self_body"]
    try:
        self_body = None
        if self_body_raw is not None:
            if not isinstance(self_body_raw, dict):
                raise DomainSerializationError("invalid_object", f"{path}.self_body")
            self_body = _decode_observed_self(self_body_raw, path=f"{path}.self_body")
        day_phase_raw = data["day_phase"]
        day_phase = None
        if day_phase_raw is not None:
            if not isinstance(day_phase_raw, str):
                raise DomainSerializationError("invalid_enum", f"{path}.day_phase")
            day_phase = DayPhase(day_phase_raw)
        weather_raw = data["weather_condition"]
        weather_condition = None
        if weather_raw is not None:
            if not isinstance(weather_raw, str):
                raise DomainSerializationError(
                    "invalid_enum", f"{path}.weather_condition"
                )
            weather_condition = WeatherCondition(weather_raw)
        season = _optional_season(data, path=path)
        band = _optional_temperature_band(data, path=path)
        hazard_kinds = _optional_hazard_kinds(data, path=path)
        regional_context = None
        if "regional_context" in data and data["regional_context"] is not None:
            if not isinstance(data["regional_context"], dict):
                raise DomainSerializationError(
                    "invalid_object", f"{path}.regional_context"
                )
            regional_context = _decode_observed_regional_context(
                data["regional_context"], path=f"{path}.regional_context"
            )
        return Observation(
            world_id=WorldId(_str_field(data, "world_id", path=path)),
            observer_id=EntityId(_str_field(data, "observer_id", path=path)),
            revision=WorldRevision(_int_field(data, "revision", path=path)),
            tick=_int_field(data, "tick", path=path),
            self_body=self_body,
            locations=_decode_object_list(
                data["locations"],
                _decode_observed_location,
                path=f"{path}.locations",
            ),
            items=tuple(
                _decode_observed_item(
                    item, path=f"{path}.items[{index}]", wire_schema=wire_schema
                )
                for index, item in enumerate(data["items"])
            ),
            resources=_decode_object_list(
                data["resources"],
                _decode_observed_resource,
                path=f"{path}.resources",
            ),
            structures=_decode_object_list(
                data.get("structures", []),
                _decode_observed_structure,
                path=f"{path}.structures",
            ),
            artifacts=_decode_object_list(
                data.get("artifacts", []),
                _decode_observed_artifact,
                path=f"{path}.artifacts",
            ),
            repositories=_decode_object_list(
                data.get("repositories", []),
                _decode_observed_repository,
                path=f"{path}.repositories",
            ),
            collective_projects=_decode_object_list(
                data.get("collective_projects", []),
                _decode_observed_collective_project,
                path=f"{path}.collective_projects",
            ),
            exits=_decode_object_list(
                data["exits"], _decode_visible_exit, path=f"{path}.exits"
            ),
            visible_bodies=_decode_object_list(
                data["visible_bodies"],
                _decode_visible_body,
                path=f"{path}.visible_bodies",
            ),
            occurrences=_decode_object_list(
                data["occurrences"],
                _decode_observed_occurrence,
                path=f"{path}.occurrences",
            ),
            communications=_decode_object_list(
                data["communications"],
                _decode_observed_communication,
                path=f"{path}.communications",
            ),
            hour=None if data["hour"] is None else _int_field(data, "hour", path=path),
            day_phase=day_phase,
            visibility=(
                None
                if data["visibility"] is None
                else _float_field(data, "visibility", path=path)
            ),
            weather_condition=weather_condition,
            season=season,
            temperature_band=band,
            hazard_kinds=hazard_kinds,
            exchange_visible_holdings=_decode_exchange_holdings(
                data.get("exchange_visible_holdings"), path=path
            ),
            regional_context=regional_context,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_structure(value: ObservedStructure) -> dict[str, Any]:
    return {
        "entity_id": value.entity_id.value,
        "integrity": value.integrity,
        "kind": value.kind.value,
        "location_id": value.location_id.value,
        "stored_quantity": value.stored_quantity,
    }


def _decode_observed_structure(data: dict[str, Any], *, path: str) -> ObservedStructure:
    from world.production import StructureKind

    _require_keys(
        data,
        {"entity_id", "location_id", "kind", "integrity", "stored_quantity"},
        path=path,
    )
    try:
        return ObservedStructure(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            location_id=EntityId(_str_field(data, "location_id", path=path)),
            kind=StructureKind(_str_field(data, "kind", path=path)),
            integrity=_float_field(data, "integrity", path=path),
            stored_quantity=_int_field(data, "stored_quantity", path=path),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_artifact(value: ObservedArtifact) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "author_id": value.author_id.value,
        "content": _encode_artifact_content(value.content),
        "content_revision": value.content_revision,
        "created_tick": value.created_tick,
        "entity_id": value.entity_id.value,
        "kind": value.kind.value,
        "placement": value.placement.value,
    }
    if value.record_genre is not None:
        payload["record_genre"] = value.record_genre.value
    if value.parent_artifact_id is not None:
        payload["parent_artifact_id"] = value.parent_artifact_id.value
    if value.source_artifact_id is not None:
        payload["source_artifact_id"] = value.source_artifact_id.value
    if value.copy_generation is not None:
        payload["copy_generation"] = value.copy_generation
    if value.integrity is not None:
        payload["integrity"] = value.integrity.value
    if value.annotation_revisions is not None:
        payload["annotation_revisions"] = value.annotation_revisions
    if value.lost_mark_count is not None:
        payload["lost_mark_count"] = value.lost_mark_count
    if value.custodian_repository_id is not None:
        payload["custodian_repository_id"] = value.custodian_repository_id.value
    return payload


def _decode_observed_artifact(data: dict[str, Any], *, path: str) -> ObservedArtifact:
    base = {
        "entity_id",
        "kind",
        "author_id",
        "created_tick",
        "content",
        "content_revision",
        "placement",
    }
    optional = {
        "record_genre",
        "parent_artifact_id",
        "source_artifact_id",
        "copy_generation",
        "integrity",
        "annotation_revisions",
        "lost_mark_count",
        "custodian_repository_id",
    }
    if set(data) - (base | optional) or not base.issubset(data):
        raise DomainSerializationError("invalid_fields", path)
    try:
        from world.artifacts import DurableRecordGenre, RecordIntegrity

        genre_raw = data.get("record_genre")
        record_genre = None if genre_raw is None else DurableRecordGenre(str(genre_raw))
        parent_raw = data.get("parent_artifact_id")
        parent_id = None if parent_raw is None else EntityId(str(parent_raw))
        source_raw = data.get("source_artifact_id")
        source_id = None if source_raw is None else EntityId(str(source_raw))
        integrity_raw = data.get("integrity")
        integrity = (
            None if integrity_raw is None else RecordIntegrity(str(integrity_raw))
        )
        custodian_raw = data.get("custodian_repository_id")
        custodian_id = None if custodian_raw is None else EntityId(str(custodian_raw))
        return ObservedArtifact(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            kind=ArtifactKind(_str_field(data, "kind", path=path)),
            author_id=EntityId(_str_field(data, "author_id", path=path)),
            created_tick=_int_field(data, "created_tick", path=path),
            content=_decode_artifact_content(data["content"], path=f"{path}.content"),
            content_revision=_int_field(data, "content_revision", path=path),
            placement=ObservedItemPlacement(_str_field(data, "placement", path=path)),
            record_genre=record_genre,
            parent_artifact_id=parent_id,
            source_artifact_id=source_id,
            copy_generation=(
                None
                if "copy_generation" not in data
                else _int_field(data, "copy_generation", path=path)
            ),
            integrity=integrity,
            annotation_revisions=(
                None
                if "annotation_revisions" not in data
                else _int_field(data, "annotation_revisions", path=path)
            ),
            lost_mark_count=(
                None
                if "lost_mark_count" not in data
                else _int_field(data, "lost_mark_count", path=path)
            ),
            custodian_repository_id=custodian_id,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_collective_project(
    value: ObservedCollectiveProject,
) -> dict[str, Any]:
    payload = {
        "contributions": [
            {
                "accepted": row.accepted,
                "actor_id": row.actor_id.value,
                "item_id": None if row.item_id is None else row.item_id.value,
                "labor_delta": row.labor_delta,
                "tick": row.tick,
            }
            for row in value.contributions
        ],
        "kind": value.kind,
        "labor_done": value.labor_done,
        "location_id": value.location_id.value,
        "materials_done": value.materials_done,
        "project_id": value.project_id.value,
        "status": value.status,
    }
    if value.linked_structure_id is not None:
        payload["linked_structure_id"] = value.linked_structure_id.value
    if value.public_acts:
        payload["public_acts"] = [
            {
                "act": row.act.value,
                "actor_id": row.actor_id.value,
                "source": row.source.value,
                "tick": row.tick,
            }
            for row in value.public_acts
        ]
    return payload


def _decode_observed_collective_project(
    data: dict[str, Any], *, path: str
) -> ObservedCollectiveProject:
    required = {
        "project_id",
        "location_id",
        "kind",
        "status",
        "labor_done",
        "materials_done",
        "contributions",
    }
    if "public_acts" in data:
        required.add("public_acts")
    if "linked_structure_id" in data:
        required.add("linked_structure_id")
    if set(data) != required:
        raise DomainSerializationError("invalid_fields", path)
    raw_rows = data["contributions"]
    if not isinstance(raw_rows, list):
        raise DomainSerializationError("invalid_array", f"{path}.contributions")
    rows: list[ObservedProjectContribution] = []
    for index, raw in enumerate(raw_rows):
        row_path = f"{path}.contributions[{index}]"
        if not isinstance(raw, dict):
            raise DomainSerializationError("invalid_object", row_path)
        if set(raw) != {"actor_id", "tick", "accepted", "labor_delta", "item_id"}:
            raise DomainSerializationError("invalid_fields", row_path)
        item_raw = raw["item_id"]
        rows.append(
            ObservedProjectContribution(
                actor_id=EntityId(_str_field(raw, "actor_id", path=row_path)),
                tick=_int_field(raw, "tick", path=row_path),
                accepted=raw["accepted"] is True,
                labor_delta=_int_field(raw, "labor_delta", path=row_path),
                item_id=(
                    None
                    if item_raw is None
                    else EntityId(_str_field(raw, "item_id", path=row_path))
                ),
            )
        )
    from world.collective_projects import (
        PublicGoodAct,
        PublicGoodActKind,
        PublicGoodActSource,
    )

    public_acts: list[PublicGoodAct] = []
    raw_acts = data.get("public_acts", [])
    if not isinstance(raw_acts, list):
        raise DomainSerializationError("invalid_array", f"{path}.public_acts")
    for index, raw in enumerate(raw_acts):
        row_path = f"{path}.public_acts[{index}]"
        if not isinstance(raw, dict):
            raise DomainSerializationError("invalid_object", row_path)
        if set(raw) != {"actor_id", "tick", "act", "source"}:
            raise DomainSerializationError("invalid_fields", row_path)
        try:
            public_acts.append(
                PublicGoodAct(
                    actor_id=EntityId(_str_field(raw, "actor_id", path=row_path)),
                    tick=_int_field(raw, "tick", path=row_path),
                    act=PublicGoodActKind(_str_field(raw, "act", path=row_path)),
                    source=PublicGoodActSource(
                        _str_field(raw, "source", path=row_path)
                    ),
                )
            )
        except ValueError as exc:
            raise DomainSerializationError("invalid_model", row_path) from exc
    linked_raw = data.get("linked_structure_id")
    return ObservedCollectiveProject(
        project_id=EntityId(_str_field(data, "project_id", path=path)),
        location_id=EntityId(_str_field(data, "location_id", path=path)),
        kind=_str_field(data, "kind", path=path),
        status=_str_field(data, "status", path=path),
        labor_done=_int_field(data, "labor_done", path=path),
        materials_done=_int_field(data, "materials_done", path=path),
        contributions=tuple(rows),
        public_acts=tuple(public_acts),
        linked_structure_id=(
            None
            if linked_raw is None
            else EntityId(_str_field(data, "linked_structure_id", path=path))
        ),
    )


def _encode_observed_repository(value: ObservedRepository) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "location_id": value.location_id.value,
        "member_count": value.member_count,
        "repository_id": value.repository_id.value,
        "status": value.status,
    }
    if value.access_mode is not None:
        payload["access_mode"] = value.access_mode
    if value.structure_id is not None:
        payload["structure_id"] = value.structure_id.value
    if value.founder_ids is not None:
        payload["founder_ids"] = [item.value for item in value.founder_ids]
    if value.index_entry_count is not None:
        payload["index_entry_count"] = value.index_entry_count
    if value.last_maintained_tick is not None:
        payload["last_maintained_tick"] = value.last_maintained_tick
    if value.neglect_streak is not None:
        payload["neglect_streak"] = value.neglect_streak
    if value.index_entry_ids is not None:
        payload["index_entry_ids"] = list(value.index_entry_ids)
    return payload


def _decode_observed_repository(
    data: dict[str, Any], *, path: str
) -> ObservedRepository:
    base = {"repository_id", "location_id", "status", "member_count"}
    optional = {
        "access_mode",
        "structure_id",
        "founder_ids",
        "index_entry_count",
        "last_maintained_tick",
        "neglect_streak",
        "index_entry_ids",
    }
    if set(data) - (base | optional) or not base.issubset(data):
        raise DomainSerializationError("invalid_fields", path)
    try:
        structure_raw = data.get("structure_id")
        structure_id = None if structure_raw is None else EntityId(str(structure_raw))
        founders_raw = data.get("founder_ids")
        founder_ids = None
        if founders_raw is not None:
            if not isinstance(founders_raw, list):
                raise DomainSerializationError("invalid_fields", path)
            founder_ids = tuple(EntityId(str(item)) for item in founders_raw)
        entry_ids_raw = data.get("index_entry_ids")
        index_entry_ids = None
        if entry_ids_raw is not None:
            if not isinstance(entry_ids_raw, list):
                raise DomainSerializationError("invalid_fields", path)
            index_entry_ids = tuple(str(item) for item in entry_ids_raw)
        return ObservedRepository(
            repository_id=EntityId(_str_field(data, "repository_id", path=path)),
            location_id=EntityId(_str_field(data, "location_id", path=path)),
            status=_str_field(data, "status", path=path),
            member_count=_int_field(data, "member_count", path=path),
            access_mode=(
                None
                if "access_mode" not in data
                else _str_field(data, "access_mode", path=path)
            ),
            structure_id=structure_id,
            founder_ids=founder_ids,
            index_entry_count=(
                None
                if "index_entry_count" not in data
                else _int_field(data, "index_entry_count", path=path)
            ),
            last_maintained_tick=(
                None
                if "last_maintained_tick" not in data
                else _int_field(data, "last_maintained_tick", path=path)
            ),
            neglect_streak=(
                None
                if "neglect_streak" not in data
                else _int_field(data, "neglect_streak", path=path)
            ),
            index_entry_ids=index_entry_ids,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_location(value: ObservedLocation) -> dict[str, Any]:
    return {"entity_id": value.entity_id.value, "name": value.name}


def _decode_observed_location(data: dict[str, Any], *, path: str) -> ObservedLocation:
    _require_keys(data, {"entity_id", "name"}, path=path)
    try:
        return ObservedLocation(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            name=_str_field(data, "name", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_item(
    value: ObservedItem, *, wire_schema: int = 1
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "entity_id": value.entity_id.value,
        "kind": value.kind.value,
        "load": value.load.value,
        "name": value.name,
        "placement": value.placement.value,
    }
    if value.instrument is not None or value.reference is not None:
        if wire_schema != 2:
            raise DomainSerializationError("unsupported_schema_version", "$.items")
    if value.instrument is not None:
        from simulation.measurement_serialization import encode_measurement_unit

        payload["instrument"] = {
            "adjustment_mark_present": value.instrument.adjustment_mark_present,
            "nominal_step_milli": value.instrument.nominal_step_milli,
            "quantity": value.instrument.quantity.value,
            "unit": encode_measurement_unit(value.instrument.unit),
            "wear": value.instrument.wear.value,
        }
    if value.reference is not None:
        from simulation.measurement_serialization import encode_measurement_unit

        payload["reference"] = {
            "nominal_value_milli": value.reference.nominal_value_milli,
            "unit": encode_measurement_unit(value.reference.unit),
        }
    return payload


def _decode_exchange_holdings(
    data: object, *, path: str
) -> tuple[ExchangeVisibleHolding, ...] | None:
    if data is None:
        return None
    if not isinstance(data, list):
        raise DomainSerializationError(
            "invalid_array", f"{path}.exchange_visible_holdings"
        )
    copied: list[ExchangeVisibleHolding] = []
    for index, raw in enumerate(data):
        item_path = f"{path}.exchange_visible_holdings[{index}]"
        if not isinstance(raw, dict):
            raise DomainSerializationError("invalid_object", item_path)
        if "reservation" in raw or "health" in raw or "hunger" in raw:
            raise DomainSerializationError("invalid_fields", item_path)
        _require_keys(raw, {"body_id", "item_id", "kind", "load"}, path=item_path)
        copied.append(
            ExchangeVisibleHolding(
                body_id=EntityId(_str_field(raw, "body_id", path=item_path)),
                item_id=EntityId(_str_field(raw, "item_id", path=item_path)),
                kind=ItemKind(_str_field(raw, "kind", path=item_path)),
                load=ItemLoad(_int_field(raw, "load", path=item_path)),
            )
        )
    return tuple(copied)


def _decode_observed_item(
    data: dict[str, Any], *, path: str, wire_schema: int = 1
) -> ObservedItem:
    base_keys = {"entity_id", "name", "kind", "load", "placement"}
    allowed = base_keys | ({"instrument", "reference"} if wire_schema == 2 else set())
    _require_keys(data, base_keys, path=path, optional=allowed - base_keys)
    from world.measurement import (
        InstrumentAppearance,
        InstrumentWearBand,
        MeasurementQuantity,
        ReferenceAppearance,
    )

    instrument = None
    reference = None
    try:
        if "instrument" in data:
            raw = data["instrument"]
            if not isinstance(raw, dict):
                raise DomainSerializationError("invalid_object", f"{path}.instrument")
            _require_keys(
                raw,
                {
                    "adjustment_mark_present",
                    "nominal_step_milli",
                    "quantity",
                    "unit",
                    "wear",
                },
                path=f"{path}.instrument",
            )
            from simulation.measurement_serialization import decode_measurement_unit

            instrument = InstrumentAppearance(
                quantity=MeasurementQuantity(
                    _str_field(raw, "quantity", path=f"{path}.instrument")
                ),
                unit=decode_measurement_unit(
                    raw["unit"], path=f"{path}.instrument.unit"
                ),
                nominal_step_milli=_int_field(
                    raw, "nominal_step_milli", path=f"{path}.instrument"
                ),
                wear=InstrumentWearBand(
                    _str_field(raw, "wear", path=f"{path}.instrument")
                ),
                adjustment_mark_present=raw["adjustment_mark_present"],
            )
        if "reference" in data:
            raw = data["reference"]
            if not isinstance(raw, dict):
                raise DomainSerializationError("invalid_object", f"{path}.reference")
            _require_keys(
                raw,
                {"nominal_value_milli", "unit"},
                path=f"{path}.reference",
            )
            from simulation.measurement_serialization import decode_measurement_unit

            reference = ReferenceAppearance(
                unit=decode_measurement_unit(
                    raw["unit"], path=f"{path}.reference.unit"
                ),
                nominal_value_milli=_int_field(
                    raw, "nominal_value_milli", path=f"{path}.reference"
                ),
            )
        return ObservedItem(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            name=_str_field(data, "name", path=path),
            kind=ItemKind(_str_field(data, "kind", path=path)),
            load=ItemLoad(_int_field(data, "load", path=path)),
            placement=ObservedItemPlacement(_str_field(data, "placement", path=path)),
            instrument=instrument,
            reference=reference,
        )
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_resource(value: ObservedResource) -> dict[str, Any]:
    return {
        "entity_id": value.entity_id.value,
        "kind": value.kind.value,
        "name": value.name,
        "quantity": value.quantity,
        "unit": value.unit,
    }


def _decode_observed_resource(data: dict[str, Any], *, path: str) -> ObservedResource:
    _require_keys(data, {"entity_id", "name", "kind", "quantity", "unit"}, path=path)
    try:
        return ObservedResource(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            name=_str_field(data, "name", path=path),
            kind=ResourceKind(_str_field(data, "kind", path=path)),
            quantity=_float_field(data, "quantity", path=path),
            unit=_str_field(data, "unit", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_self(value: ObservedSelf) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "carry_capacity": value.carry_capacity.value,
        "entity_id": value.entity_id.value,
        "fatigue": value.fatigue.value,
        "health": value.health.value,
        "hunger": value.hunger.value,
        "inventory": [item.value for item in value.inventory],
        "life_status": value.life_status.value,
        "location_id": value.location_id.value,
        "temperature": value.temperature.value,
        "thirst": value.thirst.value,
    }
    if value.lifecycle is not None:
        payload["lifecycle"] = _encode_observed_lifecycle(value.lifecycle)
    if value.kinship_visible is not None:
        payload["kinship_visible"] = _encode_observed_kinship_visible(
            value.kinship_visible
        )
    if getattr(value, "dependency_needs", None) is not None:
        payload["dependency_needs"] = _encode_observed_dependency_needs(
            value.dependency_needs
        )
    if value.journey is not None:
        payload["journey"] = _encode_observed_journey(value.journey)
    if value.symptom_cue is not None:
        payload["symptom_cue"] = value.symptom_cue
    return payload


def _encode_observed_journey(value: ObservedJourney) -> dict[str, Any]:
    return {
        "arrival_wait_deadline_tick": value.arrival_wait_deadline_tick,
        "destination_location_id": value.destination_location_id.value,
        "destination_region_id": value.destination_region_id,
        "due_tick": value.due_tick,
        "origin_location_id": value.origin_location_id.value,
        "origin_region_id": value.origin_region_id,
        "participant_count": value.participant_count,
        "phase": value.phase.value,
        "start_tick": value.start_tick,
    }


def _decode_observed_journey(data: dict[str, Any], *, path: str) -> ObservedJourney:
    _require_keys(
        data,
        {
            "arrival_wait_deadline_tick",
            "destination_location_id",
            "destination_region_id",
            "due_tick",
            "origin_location_id",
            "origin_region_id",
            "participant_count",
            "phase",
            "start_tick",
        },
        path=path,
    )
    for field_name in ("origin_region_id", "destination_region_id"):
        if data[field_name] is not None and type(data[field_name]) is not str:
            raise DomainSerializationError("invalid_string", f"{path}.{field_name}")
    try:
        return ObservedJourney(
            origin_location_id=EntityId(
                _str_field(data, "origin_location_id", path=path)
            ),
            destination_location_id=EntityId(
                _str_field(data, "destination_location_id", path=path)
            ),
            origin_region_id=data["origin_region_id"],
            destination_region_id=data["destination_region_id"],
            start_tick=_int_field(data, "start_tick", path=path),
            due_tick=_int_field(data, "due_tick", path=path),
            arrival_wait_deadline_tick=_int_field(
                data, "arrival_wait_deadline_tick", path=path
            ),
            phase=ObservedJourneyPhase(_str_field(data, "phase", path=path)),
            participant_count=_int_field(data, "participant_count", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_regional_context(
    value: ObservedRegionalContext,
) -> dict[str, Any]:
    return {"label": value.label, "region_id": value.region_id}


def _decode_observed_regional_context(
    data: dict[str, Any], *, path: str
) -> ObservedRegionalContext:
    _require_keys(data, {"label", "region_id"}, path=path)
    if data["label"] is not None and type(data["label"]) is not str:
        raise DomainSerializationError("invalid_string", f"{path}.label")
    if data["region_id"] is not None and type(data["region_id"]) is not str:
        raise DomainSerializationError("invalid_string", f"{path}.region_id")
    try:
        return ObservedRegionalContext(region_id=data["region_id"], label=data["label"])
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _decode_observed_self(data: dict[str, Any], *, path: str) -> ObservedSelf:
    _require_keys(
        data,
        {
            "entity_id",
            "location_id",
            "health",
            "hunger",
            "thirst",
            "fatigue",
            "temperature",
            "inventory",
            "life_status",
            "carry_capacity",
        },
        path=path,
        optional={
            "lifecycle",
            "kinship_visible",
            "dependency_needs",
            "journey",
            "symptom_cue",
        },
    )
    inventory_raw = data["inventory"]
    if not isinstance(inventory_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.inventory")
    try:
        inventory_items: list[EntityId] = []
        for index, item in enumerate(inventory_raw):
            if not isinstance(item, str):
                raise DomainSerializationError(
                    "invalid_string", f"{path}.inventory[{index}]"
                )
            inventory_items.append(EntityId(item))
        inventory = tuple(inventory_items)
        lifecycle = None
        if "lifecycle" in data and data["lifecycle"] is not None:
            if not isinstance(data["lifecycle"], dict):
                raise DomainSerializationError("invalid_object", f"{path}.lifecycle")
            lifecycle = _decode_observed_lifecycle(
                data["lifecycle"], path=f"{path}.lifecycle"
            )
        kinship_visible = None
        if "kinship_visible" in data and data["kinship_visible"] is not None:
            if not isinstance(data["kinship_visible"], dict):
                raise DomainSerializationError(
                    "invalid_object", f"{path}.kinship_visible"
                )
            kinship_visible = _decode_observed_kinship_visible(
                data["kinship_visible"], path=f"{path}.kinship_visible"
            )
        dependency_needs = None
        if "dependency_needs" in data and data["dependency_needs"] is not None:
            if not isinstance(data["dependency_needs"], dict):
                raise DomainSerializationError(
                    "invalid_object", f"{path}.dependency_needs"
                )
            dependency_needs = _decode_observed_dependency_needs(
                data["dependency_needs"], path=f"{path}.dependency_needs"
            )
        journey = None
        if "journey" in data and data["journey"] is not None:
            if not isinstance(data["journey"], dict):
                raise DomainSerializationError("invalid_object", f"{path}.journey")
            journey = _decode_observed_journey(data["journey"], path=f"{path}.journey")
        symptom_cue: Literal["unwell"] | None = None
        if "symptom_cue" in data and data["symptom_cue"] is not None:
            cue = data["symptom_cue"]
            if cue != "unwell":
                raise DomainSerializationError("invalid_string", f"{path}.symptom_cue")
            symptom_cue = "unwell"
        return ObservedSelf(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            location_id=EntityId(_str_field(data, "location_id", path=path)),
            health=Health(_float_field(data, "health", path=path)),
            hunger=Hunger(_float_field(data, "hunger", path=path)),
            thirst=Thirst(_float_field(data, "thirst", path=path)),
            fatigue=Fatigue(_float_field(data, "fatigue", path=path)),
            temperature=TemperatureCelsius(
                _float_field(data, "temperature", path=path)
            ),
            inventory=inventory,
            life_status=LifeStatus(_str_field(data, "life_status", path=path)),
            carry_capacity=CarryCapacity(_int_field(data, "carry_capacity", path=path)),
            lifecycle=lifecycle,
            kinship_visible=kinship_visible,  # type: ignore[arg-type]
            dependency_needs=dependency_needs,  # type: ignore[arg-type]
            journey=journey,
            symptom_cue=symptom_cue,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_lifecycle(value: object) -> dict[str, Any]:
    from world.observations import ObservedLifecycle

    if type(value) is not ObservedLifecycle:
        raise TypeError("lifecycle must be ObservedLifecycle")
    return {
        "chronological_age": value.chronological_age,
        "dependency_status": value.dependency_status,
        "stage": value.stage,
    }


def _decode_observed_lifecycle(data: dict[str, Any], *, path: str) -> ObservedLifecycle:
    from world.observations import ObservedLifecycle

    _require_keys(
        data,
        {"chronological_age", "stage", "dependency_status"},
        path=path,
    )
    try:
        return ObservedLifecycle(
            chronological_age=_int_field(data, "chronological_age", path=path),
            stage=_str_field(data, "stage", path=path),
            dependency_status=_str_field(data, "dependency_status", path=path),
        )
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_kinship_visible(value: object) -> dict[str, Any]:
    from world.observations import ObservedKinshipVisible

    if type(value) is not ObservedKinshipVisible:
        raise TypeError("kinship_visible must be ObservedKinshipVisible")
    return {
        "children": list(value.children),
        "parents": list(value.parents),
    }


def _decode_observed_kinship_visible(data: dict[str, Any], *, path: str) -> object:
    from world.observations import ObservedKinshipVisible

    _require_keys(data, {"parents", "children"}, path=path)
    parents_raw = data["parents"]
    children_raw = data["children"]
    if not isinstance(parents_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.parents")
    if not isinstance(children_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.children")
    try:
        parents_list: list[str] = []
        for index, item in enumerate(parents_raw):
            if not isinstance(item, str):
                raise DomainSerializationError(
                    "invalid_string", f"{path}.parents[{index}]"
                )
            parents_list.append(item)
        children_list: list[str] = []
        for index, item in enumerate(children_raw):
            if not isinstance(item, str):
                raise DomainSerializationError(
                    "invalid_string", f"{path}.children[{index}]"
                )
            children_list.append(item)
        return ObservedKinshipVisible(
            parents=tuple(parents_list), children=tuple(children_list)
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_dependency_needs(value: object) -> dict[str, Any]:
    from world.observations import ObservedDependencyNeeds

    if type(value) is not ObservedDependencyNeeds:
        raise TypeError("dependency_needs must be ObservedDependencyNeeds")
    return {
        "needs": [
            {
                "critical": item.critical,
                "deficit": item.deficit,
                "need_id": item.need_id,
            }
            for item in value.needs
        ]
    }


def _decode_observed_dependency_needs(data: dict[str, Any], *, path: str) -> object:
    from world.observations import ObservedDependencyNeed, ObservedDependencyNeeds

    _require_keys(data, {"needs"}, path=path)
    needs_raw = data["needs"]
    if not isinstance(needs_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.needs")
    try:
        rows: list[ObservedDependencyNeed] = []
        for index, item in enumerate(needs_raw):
            if not isinstance(item, dict):
                raise DomainSerializationError(
                    "invalid_object", f"{path}.needs[{index}]"
                )
            _require_keys(
                item,
                {"need_id", "deficit", "critical"},
                path=f"{path}.needs[{index}]",
            )
            critical = item["critical"]
            if type(critical) is not bool:
                raise DomainSerializationError(
                    "invalid_bool", f"{path}.needs[{index}].critical"
                )
            rows.append(
                ObservedDependencyNeed(
                    need_id=_str_field(item, "need_id", path=f"{path}.needs[{index}]"),
                    deficit=_float_field(
                        item, "deficit", path=f"{path}.needs[{index}]"
                    ),
                    critical=critical,
                )
            )
        return ObservedDependencyNeeds(needs=tuple(rows))
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_visible_exit(value: VisibleExit) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "destination_id": value.destination_id.value,
        "name": value.name,
    }
    if value.travel_duration_ticks is not None:
        payload["travel_duration_ticks"] = value.travel_duration_ticks
        payload["fatigue_cost"] = value.fatigue_cost
        payload["destination_region_id"] = value.destination_region_id
    if value.route_status is not None:
        payload["route_status"] = value.route_status
        payload["route_seasonal_availability"] = value.route_seasonal_availability
        payload["route_blockage_cause"] = value.route_blockage_cause
        payload["route_capacity"] = value.route_capacity
        payload["route_risk"] = value.route_risk
        payload["route_infrastructure_quality"] = value.route_infrastructure_quality
    return payload


def _decode_visible_exit(data: dict[str, Any], *, path: str) -> VisibleExit:
    regional_fields = {
        "travel_duration_ticks",
        "fatigue_cost",
        "destination_region_id",
    }
    route_fields = {
        "route_status",
        "route_seasonal_availability",
        "route_blockage_cause",
        "route_capacity",
        "route_risk",
        "route_infrastructure_quality",
    }
    if bool(set(data) & regional_fields) and not regional_fields <= set(data):
        raise DomainSerializationError("invalid_fields", path)
    if bool(set(data) & route_fields) and not route_fields <= set(data):
        raise DomainSerializationError("invalid_fields", path)
    _require_keys(
        data,
        {"destination_id", "name"},
        path=path,
        optional=regional_fields | route_fields,
    )
    destination_region_id = data.get("destination_region_id")
    if destination_region_id is not None and type(destination_region_id) is not str:
        raise DomainSerializationError(
            "invalid_string", f"{path}.destination_region_id"
        )
    try:
        return VisibleExit(
            destination_id=EntityId(_str_field(data, "destination_id", path=path)),
            name=_str_field(data, "name", path=path),
            travel_duration_ticks=(
                None
                if "travel_duration_ticks" not in data
                else _int_field(data, "travel_duration_ticks", path=path)
            ),
            fatigue_cost=(
                None
                if "fatigue_cost" not in data
                else _float_field(data, "fatigue_cost", path=path)
            ),
            destination_region_id=destination_region_id,
            route_status=(
                None
                if "route_status" not in data
                else _str_field(data, "route_status", path=path)
            ),
            route_seasonal_availability=(
                None
                if "route_seasonal_availability" not in data
                else _str_field(data, "route_seasonal_availability", path=path)
            ),
            route_blockage_cause=(
                None
                if "route_blockage_cause" not in data
                else _str_field(data, "route_blockage_cause", path=path)
            ),
            route_capacity=(
                None
                if "route_capacity" not in data
                else _int_field(data, "route_capacity", path=path)
            ),
            route_risk=(
                None
                if "route_risk" not in data
                else _float_field(data, "route_risk", path=path)
            ),
            route_infrastructure_quality=(
                None
                if "route_infrastructure_quality" not in data
                else _float_field(data, "route_infrastructure_quality", path=path)
            ),
        )
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_visible_body(value: VisibleBody) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "coarse_health": value.coarse_health.value,
        "entity_id": value.entity_id.value,
        "life_status": value.life_status.value,
    }
    if value.lifecycle is not None:
        payload["lifecycle"] = _encode_observed_lifecycle(value.lifecycle)
    if value.kinship_visible is not None:
        payload["kinship_visible"] = _encode_observed_kinship_visible(
            value.kinship_visible
        )
    if value.dependency_needs is not None:
        payload["dependency_needs"] = _encode_observed_dependency_needs(
            value.dependency_needs
        )
    return payload


def _decode_visible_body(data: dict[str, Any], *, path: str) -> VisibleBody:
    _require_keys(
        data,
        {"entity_id", "life_status", "coarse_health"},
        path=path,
        optional={"lifecycle", "kinship_visible", "dependency_needs"},
    )
    try:
        lifecycle = None
        if "lifecycle" in data and data["lifecycle"] is not None:
            if not isinstance(data["lifecycle"], dict):
                raise DomainSerializationError("invalid_object", f"{path}.lifecycle")
            lifecycle = _decode_observed_lifecycle(
                data["lifecycle"], path=f"{path}.lifecycle"
            )
        kinship_visible = None
        if "kinship_visible" in data and data["kinship_visible"] is not None:
            if not isinstance(data["kinship_visible"], dict):
                raise DomainSerializationError(
                    "invalid_object", f"{path}.kinship_visible"
                )
            kinship_visible = _decode_observed_kinship_visible(
                data["kinship_visible"], path=f"{path}.kinship_visible"
            )
        dependency_needs = None
        if "dependency_needs" in data and data["dependency_needs"] is not None:
            if not isinstance(data["dependency_needs"], dict):
                raise DomainSerializationError(
                    "invalid_object", f"{path}.dependency_needs"
                )
            dependency_needs = _decode_observed_dependency_needs(
                data["dependency_needs"], path=f"{path}.dependency_needs"
            )
        return VisibleBody(
            entity_id=EntityId(_str_field(data, "entity_id", path=path)),
            life_status=LifeStatus(_str_field(data, "life_status", path=path)),
            coarse_health=CoarseHealth(_str_field(data, "coarse_health", path=path)),
            lifecycle=lifecycle,
            kinship_visible=kinship_visible,  # type: ignore[arg-type]
            dependency_needs=dependency_needs,  # type: ignore[arg-type]
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_structured_utterance(value: StructuredUtterance) -> dict[str, Any]:
    return {
        "content": {
            "concepts": list(value.content.concepts),
            "relations": [
                {
                    "object": relation.object,
                    "predicate": relation.predicate,
                    "subject": relation.subject,
                }
                for relation in value.content.relations
            ],
            "text": value.content.text,
        },
        "declared": {
            "communication_id": value.declared.communication_id.value,
            "hop_count": value.declared.hop_count,
            "immediate_source_id": value.declared.immediate_source_id.value,
            "parent_communication_id": (
                None
                if value.declared.parent_communication_id is None
                else value.declared.parent_communication_id.value
            ),
            "root_communication_id": value.declared.root_communication_id.value,
            "sender_confidence": value.declared.sender_confidence,
            "source_agent_chain": [
                item.value for item in value.declared.source_agent_chain
            ],
            "source_basis": value.declared.source_basis.value,
        },
    }


def _decode_structured_utterance(data: object, *, path: str) -> StructuredUtterance:
    if not isinstance(data, dict):
        raise DomainSerializationError("invalid_object", path)
    _require_keys(data, {"content", "declared"}, path=path)
    content_raw = data["content"]
    declared_raw = data["declared"]
    if not isinstance(content_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.content")
    if not isinstance(declared_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.declared")
    _require_keys(
        content_raw,
        {"text", "concepts", "relations"},
        path=f"{path}.content",
    )
    _require_keys(
        declared_raw,
        {
            "communication_id",
            "immediate_source_id",
            "parent_communication_id",
            "source_agent_chain",
            "hop_count",
            "sender_confidence",
            "source_basis",
        },
        optional={"root_communication_id"},
        path=f"{path}.declared",
    )
    concepts_raw = content_raw["concepts"]
    relations_raw = content_raw["relations"]
    chain_raw = declared_raw["source_agent_chain"]
    if not isinstance(concepts_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.content.concepts")
    if not isinstance(relations_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.content.relations")
    if not isinstance(chain_raw, list):
        raise DomainSerializationError(
            "invalid_array", f"{path}.declared.source_agent_chain"
        )
    try:
        relations: list[CommunicationRelation] = []
        for index, item in enumerate(relations_raw):
            item_path = f"{path}.content.relations[{index}]"
            if not isinstance(item, dict):
                raise DomainSerializationError("invalid_object", item_path)
            _require_keys(item, {"subject", "predicate", "object"}, path=item_path)
            relations.append(
                CommunicationRelation(
                    subject=_str_field(item, "subject", path=item_path),
                    predicate=_str_field(item, "predicate", path=item_path),
                    object=_str_field(item, "object", path=item_path),
                )
            )
        concepts: list[str] = []
        for index, item in enumerate(concepts_raw):
            if not isinstance(item, str):
                raise DomainSerializationError(
                    "invalid_model", f"{path}.content.concepts[{index}]"
                )
            concepts.append(item)
        parent_raw = declared_raw["parent_communication_id"]
        if parent_raw is None:
            parent_id = None
        elif isinstance(parent_raw, str):
            parent_id = CommunicationId(parent_raw)
        else:
            raise DomainSerializationError(
                "invalid_model", f"{path}.declared.parent_communication_id"
            )
        return StructuredUtterance(
            content=CommunicationContent(
                text=_str_field(content_raw, "text", path=f"{path}.content"),
                concepts=tuple(concepts),
                relations=tuple(relations),
            ),
            declared=DeclaredTransmission(
                communication_id=CommunicationId(
                    _str_field(
                        declared_raw,
                        "communication_id",
                        path=f"{path}.declared",
                    )
                ),
                immediate_source_id=EntityId(
                    _str_field(
                        declared_raw, "immediate_source_id", path=f"{path}.declared"
                    )
                ),
                parent_communication_id=parent_id,
                root_communication_id=CommunicationId(
                    _str_field(
                        declared_raw,
                        "root_communication_id",
                        path=f"{path}.declared",
                    )
                    if "root_communication_id" in declared_raw
                    else (
                        _str_field(
                            declared_raw,
                            "communication_id",
                            path=f"{path}.declared",
                        )
                        if _int_field(
                            declared_raw, "hop_count", path=f"{path}.declared"
                        )
                        == 0
                        else (
                            parent_id.value
                            if parent_id is not None
                            else _str_field(
                                declared_raw,
                                "communication_id",
                                path=f"{path}.declared",
                            )
                        )
                    )
                ),
                source_agent_chain=tuple(EntityId(str(item)) for item in chain_raw),
                hop_count=_int_field(
                    declared_raw, "hop_count", path=f"{path}.declared"
                ),
                sender_confidence=_float_field(
                    declared_raw, "sender_confidence", path=f"{path}.declared"
                ),
                source_basis=CommunicationSourceBasis(
                    _str_field(declared_raw, "source_basis", path=f"{path}.declared")
                ),
            ),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _decode_command_utterance(
    data: Mapping[str, Any], *, path: str
) -> StructuredUtterance:
    """Decode command utterance; accept legacy text-only payloads."""
    has_utterance = "utterance" in data
    has_text = "text" in data
    if has_utterance and has_text:
        raise DomainSerializationError("invalid_fields", path)
    if "recipient_id" not in data:
        raise DomainSerializationError("invalid_fields", path)
    if has_utterance:
        _require_keys(data, {"recipient_id", "utterance"}, path=path)
        return _decode_structured_utterance(data["utterance"], path=f"{path}.utterance")
    if has_text:
        _require_keys(data, {"recipient_id", "text"}, path=path)
        return legacy_text_utterance(
            text=_str_field(data, "text", path=path),
            speaker_id=EntityId("legacy-speaker"),
            event_id="legacy-command",
        )
    raise DomainSerializationError("invalid_fields", path)


def _decode_event_communication_utterance(
    fields: Mapping[str, Any],
    *,
    path: str,
    schema_version: int | None,
    speaker_id: EntityId | None,
    event_id: str | None,
) -> StructuredUtterance:
    """Decode talk/ask/tell event payload with V5 structured / legacy text paths."""
    has_utterance = "utterance" in fields
    has_text = "text" in fields
    if has_utterance and has_text:
        raise DomainSerializationError("invalid_fields", path)
    if schema_version == EVENT_SCHEMA_REPLAY_V5:
        if not has_utterance or has_text:
            raise DomainSerializationError("invalid_fields", path)
        if set(fields) - {"recipient_id", "utterance"}:
            raise DomainSerializationError("invalid_fields", path)
        utterance = _decode_structured_utterance(
            fields["utterance"], path=f"{path}.utterance"
        )
        if (
            speaker_id is not None
            and utterance.declared.immediate_source_id != speaker_id
        ):
            raise DomainSerializationError("forged_declared_source", path)
        return utterance
    # Audit and replay-v2/v3/v4: prefer text-only legacy; allow structured when present.
    if has_utterance:
        if set(fields) - {"recipient_id", "utterance"}:
            raise DomainSerializationError("invalid_fields", path)
        return _decode_structured_utterance(
            fields["utterance"], path=f"{path}.utterance"
        )
    if has_text:
        if set(fields) - {"recipient_id", "text"}:
            raise DomainSerializationError("invalid_fields", path)
        if speaker_id is None:
            raise DomainSerializationError("missing_speaker", path)
        if event_id is None:
            raise DomainSerializationError("missing_event_id", path)
        return legacy_text_utterance(
            text=_str_field(fields, "text", path=path),
            speaker_id=speaker_id,
            event_id=event_id,
        )
    raise DomainSerializationError("invalid_fields", path)


def _encode_provenance(value: ObservationProvenance) -> dict[str, Any]:
    return {
        "source_event_id": (
            None if value.source_event_id is None else value.source_event_id.value
        ),
        "source_kind": value.source_kind.value,
        "source_tick": value.source_tick,
    }


def _decode_provenance(data: dict[str, Any], *, path: str) -> ObservationProvenance:
    _require_keys(data, {"source_kind", "source_tick", "source_event_id"}, path=path)
    event_raw = data["source_event_id"]
    try:
        source_event_id = None
        if event_raw is not None:
            if not isinstance(event_raw, str):
                raise DomainSerializationError(
                    "invalid_string", f"{path}.source_event_id"
                )
            source_event_id = EventId(event_raw)
        return ObservationProvenance(
            source_kind=ObservationSourceKind(
                _str_field(data, "source_kind", path=path)
            ),
            source_tick=_int_field(data, "source_tick", path=path),
            source_event_id=source_event_id,
        )
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_occurrence(value: ObservedOccurrence) -> dict[str, Any]:
    return {
        "actor_id": None if value.actor_id is None else value.actor_id.value,
        "audience_role": value.audience_role.value,
        "destination_id": (
            None if value.destination_id is None else value.destination_id.value
        ),
        "kind": value.kind,
        "other_entity_id": (
            None if value.other_entity_id is None else value.other_entity_id.value
        ),
        "provenance": _encode_provenance(value.provenance),
        "public_facts": dict(value.public_facts),
        "success": value.success,
    }


def _decode_observed_occurrence(
    data: dict[str, Any], *, path: str
) -> ObservedOccurrence:
    _require_keys(
        data,
        {
            "provenance",
            "kind",
            "audience_role",
            "actor_id",
            "other_entity_id",
            "destination_id",
            "success",
            "public_facts",
        },
        path=path,
    )
    provenance_raw = data["provenance"]
    if not isinstance(provenance_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.provenance")
    facts_raw = data["public_facts"]
    if not isinstance(facts_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.public_facts")
    try:
        actor_raw = data["actor_id"]
        other_raw = data["other_entity_id"]
        destination_raw = data["destination_id"]
        success_raw = data["success"]
        if success_raw is not None and type(success_raw) is not bool:
            raise DomainSerializationError("invalid_bool", f"{path}.success")
        return ObservedOccurrence(
            provenance=_decode_provenance(provenance_raw, path=f"{path}.provenance"),
            kind=_str_field(data, "kind", path=path),
            audience_role=ObservationAudienceRole(
                _str_field(data, "audience_role", path=path)
            ),
            actor_id=_optional_entity_id(actor_raw, path=f"{path}.actor_id"),
            other_entity_id=_optional_entity_id(
                other_raw, path=f"{path}.other_entity_id"
            ),
            destination_id=_optional_entity_id(
                destination_raw, path=f"{path}.destination_id"
            ),
            success=success_raw,
            public_facts=facts_raw,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _encode_observed_communication(value: ObservedCommunication) -> dict[str, Any]:
    return {
        "action_kind": value.action_kind,
        "listener_id": value.listener_id.value,
        "provenance": _encode_provenance(value.provenance),
        "speaker_id": value.speaker_id.value,
        "utterance": _encode_structured_utterance(value.utterance),
    }


def _decode_observed_communication(
    data: dict[str, Any], *, path: str
) -> ObservedCommunication:
    has_utterance = "utterance" in data
    has_text = "text" in data
    if has_utterance and has_text:
        raise DomainSerializationError("invalid_fields", path)
    required = {"provenance", "speaker_id", "listener_id", "action_kind"}
    if has_utterance:
        required = required | {"utterance"}
    elif has_text:
        required = required | {"text"}
    else:
        raise DomainSerializationError("invalid_fields", path)
    _require_keys(data, required, path=path)
    provenance_raw = data["provenance"]
    if not isinstance(provenance_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.provenance")
    action_kind = _str_field(data, "action_kind", path=path)
    if action_kind not in {"talk", "ask", "tell"}:
        raise DomainSerializationError("invalid_model", f"{path}.action_kind")
    try:
        speaker_id = EntityId(_str_field(data, "speaker_id", path=path))
        provenance = _decode_provenance(provenance_raw, path=f"{path}.provenance")
        if has_utterance:
            utterance = _decode_structured_utterance(
                data["utterance"], path=f"{path}.utterance"
            )
        else:
            event_token = (
                "legacy-observation"
                if provenance.source_event_id is None
                else provenance.source_event_id.value
            )
            utterance = legacy_text_utterance(
                text=_str_field(data, "text", path=path),
                speaker_id=speaker_id,
                event_id=event_token,
            )
        return ObservedCommunication(
            provenance=provenance,
            speaker_id=speaker_id,
            listener_id=EntityId(_str_field(data, "listener_id", path=path)),
            utterance=utterance,
            action_kind=action_kind,  # type: ignore[arg-type]
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _decode_communicated_transmission(
    data: dict[str, Any], *, path: str
) -> CommunicatedTransmissionMeta:
    _require_keys(
        data,
        {
            "communication_id",
            "action_kind",
            "hop_count",
            "sender_confidence",
            "receiver_confidence",
            "content_fingerprint",
            "parent_communication_id",
            "source_agent_chain",
            "policy_version",
        },
        path=path,
        optional={"transmission_root_id"},
    )
    chain_raw = data["source_agent_chain"]
    if not isinstance(chain_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.source_agent_chain")
    try:
        parent_raw = data["parent_communication_id"]
        parent_id = None if parent_raw is None else str(parent_raw)
        root_raw = data.get("transmission_root_id", "")
        root_id = "" if root_raw is None else str(root_raw)
        return CommunicatedTransmissionMeta(
            communication_id=_str_field(data, "communication_id", path=path),
            action_kind=_str_field(data, "action_kind", path=path),
            hop_count=_int_field(data, "hop_count", path=path),
            sender_confidence=_float_field(data, "sender_confidence", path=path),
            receiver_confidence=_float_field(data, "receiver_confidence", path=path),
            content_fingerprint=_str_field(data, "content_fingerprint", path=path),
            parent_communication_id=parent_id,
            source_agent_chain=tuple(EntityId(str(item)) for item in chain_raw),
            transmission_root_id=root_id,
            policy_version=_str_field(data, "policy_version", path=path),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _optional_entity_id(value: object, *, path: str) -> EntityId | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise DomainSerializationError("invalid_string", path)
    return EntityId(value)


def _decode_occurrence_context(data: dict[str, Any], *, path: str) -> OccurrenceContext:
    _require_keys(
        data,
        {
            "origin_location_id",
            "destination_location_id",
            "affected_entity_ids",
            "private_recipient_ids",
        },
        path=path,
    )
    affected_raw = data["affected_entity_ids"]
    private_raw = data["private_recipient_ids"]
    if not isinstance(affected_raw, list) or not isinstance(private_raw, list):
        raise DomainSerializationError("invalid_array", path)
    try:
        return OccurrenceContext(
            origin_location_id=_optional_entity_id(
                data["origin_location_id"], path=f"{path}.origin_location_id"
            ),
            destination_location_id=_optional_entity_id(
                data["destination_location_id"],
                path=f"{path}.destination_location_id",
            ),
            affected_entity_ids=tuple(
                EntityId(
                    _require_str_item(item, path=f"{path}.affected_entity_ids[{index}]")
                )
                for index, item in enumerate(affected_raw)
            ),
            private_recipient_ids=tuple(
                EntityId(
                    _require_str_item(
                        item, path=f"{path}.private_recipient_ids[{index}]"
                    )
                )
                for index, item in enumerate(private_raw)
            ),
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def _require_str_item(value: object, *, path: str) -> str:
    if not isinstance(value, str):
        raise DomainSerializationError("invalid_string", path)
    return value


def _decode_object_list(raw: object, decoder: Any, *, path: str) -> tuple[Any, ...]:
    if not isinstance(raw, list):
        raise DomainSerializationError("invalid_array", path)
    items = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise DomainSerializationError("invalid_object", f"{path}[{index}]")
        items.append(decoder(item, path=f"{path}[{index}]"))
    return tuple(items)


def _encode_event_details(value: object) -> dict[str, Any]:
    details = require_event_details(value)
    match details:
        case Moved(
            destination_id=destination_id,
            resulting_location_id=resulting_location_id,
            fatigue_delta=fatigue_delta,
            resulting_fatigue=resulting_fatigue,
        ):
            payload: dict[str, Any] = {
                "destination_id": destination_id.value,
                "kind": "move",
            }
            if resulting_location_id is not None:
                payload["resulting_location_id"] = resulting_location_id.value
            if fatigue_delta is not None:
                payload["fatigue_delta"] = fatigue_delta
            if resulting_fatigue is not None:
                payload["resulting_fatigue"] = resulting_fatigue
            return payload
        case JourneyStarted(
            journey=journey,
            command_kind=command_kind,
            fatigue_delta=fatigue_delta,
            resulting_actor_fatigue=resulting_fatigue,
        ):
            return {
                "command_kind": command_kind,
                "fatigue_delta": fatigue_delta,
                "journey": {
                    "actor_body_id": journey.actor_body_id.value,
                    "arrival_wait_deadline_tick": journey.arrival_wait_deadline_tick,
                    "charged_fatigue_cost": journey.charged_fatigue_cost,
                    "destination_location_id": journey.destination_location_id.value,
                    "destination_region_id": journey.destination_region_id,
                    "due_tick": journey.due_tick,
                    "journey_id": journey.journey_id,
                    "origin_location_id": journey.origin_location_id.value,
                    "origin_region_id": journey.origin_region_id,
                    "participant_body_ids": [
                        item.value for item in journey.participant_body_ids
                    ],
                    "start_tick": journey.start_tick,
                },
                "kind": "journey_started",
                "resulting_actor_fatigue": resulting_fatigue,
            }
        case JourneyArrived(
            journey_id=journey_id,
            participant_body_ids=participants,
            origin_location_id=origin,
            destination_location_id=destination,
        ):
            return {
                "destination_location_id": destination.value,
                "journey_id": journey_id,
                "kind": "journey_arrived",
                "origin_location_id": origin.value,
                "participant_body_ids": [item.value for item in participants],
            }
        case JourneyEnded(
            journey_id=journey_id,
            participant_body_ids=participants,
            origin_location_id=origin,
            destination_location_id=destination,
            reason=reason,
        ):
            return {
                "destination_location_id": destination.value,
                "journey_id": journey_id,
                "kind": "journey_ended",
                "origin_location_id": origin.value,
                "participant_body_ids": [item.value for item in participants],
                "reason": reason,
            }
        case ContactRecorded(
            relocation_kind=relocation_kind,
            journey_id=journey_id,
            location_id=location_id,
            participant_ids=participants,
            present_ids=present,
            origin_region_id=origin_region,
            destination_region_id=destination_region,
        ):
            payload = {
                "destination_region_id": destination_region,
                "kind": "contact_recorded",
                "location_id": location_id.value,
                "origin_region_id": origin_region,
                "participant_ids": [item.value for item in participants],
                "present_ids": [item.value for item in present],
                "relocation_kind": relocation_kind,
            }
            if journey_id is not None:
                payload["journey_id"] = journey_id
            return payload
        case (
            InfrastructureConstructed(
                asset_id=asset_id,
                asset_kind=asset_kind,
                topology=topology,
                status=status,
                integrity=integrity,
                location_id=location_id,
                endpoint_location_id=endpoint,
                linked_structure_id=linked_structure,
                linked_project_id=linked_project,
                tick=tick,
            )
            | InfrastructureRepaired(
                asset_id=asset_id,
                asset_kind=asset_kind,
                topology=topology,
                status=status,
                integrity=integrity,
                location_id=location_id,
                endpoint_location_id=endpoint,
                linked_structure_id=linked_structure,
                linked_project_id=linked_project,
                tick=tick,
            )
            | InfrastructureDamaged(
                asset_id=asset_id,
                asset_kind=asset_kind,
                topology=topology,
                status=status,
                integrity=integrity,
                location_id=location_id,
                endpoint_location_id=endpoint,
                linked_structure_id=linked_structure,
                linked_project_id=linked_project,
                tick=tick,
            )
            | InfrastructureDecayed(
                asset_id=asset_id,
                asset_kind=asset_kind,
                topology=topology,
                status=status,
                integrity=integrity,
                location_id=location_id,
                endpoint_location_id=endpoint,
                linked_structure_id=linked_structure,
                linked_project_id=linked_project,
                tick=tick,
            )
            | InfrastructureDestroyed(
                asset_id=asset_id,
                asset_kind=asset_kind,
                topology=topology,
                status=status,
                integrity=integrity,
                location_id=location_id,
                endpoint_location_id=endpoint,
                linked_structure_id=linked_structure,
                linked_project_id=linked_project,
                tick=tick,
            )
        ) as infra:
            return {
                "asset_id": asset_id.value,
                "asset_kind": asset_kind,
                "endpoint_location_id": None if endpoint is None else endpoint.value,
                "integrity": integrity,
                "kind": infra.kind,
                "linked_project_id": linked_project.value,
                "linked_structure_id": (
                    None if linked_structure is None else linked_structure.value
                ),
                "location_id": location_id.value,
                "status": status,
                "tick": tick,
                "topology": topology,
            }
        case (
            RouteConditionChanged(
                origin_location_id=origin,
                destination_location_id=destination,
                previous_status=previous_status,
                current_status=current_status,
                previous_seasonal_availability=previous_availability,
                current_seasonal_availability=current_availability,
                duration_ticks=duration_ticks,
                fatigue_cost=fatigue_cost,
                capacity=capacity,
                risk=risk,
                infrastructure_quality=quality,
                blockage_cause=blockage_cause,
                reason_codes=reason_codes,
                season=season,
                as_of_tick=as_of_tick,
            ) as route_detail
        ):
            payload = {
                "as_of_tick": as_of_tick,
                "blockage_cause": blockage_cause,
                "capacity": capacity,
                "current_seasonal_availability": current_availability,
                "current_status": current_status,
                "destination_location_id": destination.value,
                "duration_ticks": duration_ticks,
                "fatigue_cost": fatigue_cost,
                "infrastructure_quality": quality,
                "kind": "route_condition_changed",
                "origin_location_id": origin.value,
                "previous_seasonal_availability": previous_availability,
                "previous_status": previous_status,
                "reason_codes": list(reason_codes),
                "risk": risk,
                "season": season,
            }
            for name in (
                "previous_duration_ticks",
                "previous_fatigue_cost",
                "previous_capacity",
                "previous_risk",
                "previous_infrastructure_quality",
                "previous_blockage_cause",
                "previous_reason_codes",
            ):
                value = getattr(route_detail, name)
                if value is not None:
                    payload[name] = (
                        list(cast(tuple[str, ...], value))
                        if name == "previous_reason_codes"
                        else value
                    )
            return payload
        case MeasurementTaken(
            reading=reading,
            instrument_before=before,
            instrument_after=after,
        ):
            return {
                "kind": "measurement_taken",
                "reading": encode_measurement_reading(reading),
                "instrument_before": encode_instrument_state(before),
                "instrument_after": encode_instrument_state(after),
            }
        case InstrumentCalibrated(
            reference_id=reference_id,
            reference_unit=reference_unit,
            nominal_value_milli=nominal_value_milli,
            reference_display_milli=reference_display_milli,
            instrument_before=before,
            instrument_after=after,
        ):
            return {
                "kind": "instrument_calibrated",
                "reference_id": reference_id.value,
                "reference_unit": encode_measurement_unit(reference_unit),
                "nominal_value_milli": nominal_value_milli,
                "reference_display_milli": reference_display_milli,
                "instrument_before": encode_instrument_state(before),
                "instrument_after": encode_instrument_state(after),
            }
        case DiseaseStateChanged(body_id=body_id, before=before, after=after):
            def _row(view: DiseaseRowView | None) -> dict[str, object] | None:
                if view is None:
                    return None
                payload: dict[str, object] = {"phase": view.phase}
                if view.due_tick is not None:
                    payload["due_tick"] = view.due_tick
                if view.symptomatic is not None:
                    payload["symptomatic"] = view.symptomatic
                return payload
            return {
                "kind": "disease_state_changed",
                "body_id": body_id.value,
                "before": _row(before),
                "after": _row(after),
            }
        case EcologicalResourceChanged(
            resource_id=resource_id,
            before_damage_tenths=before_damage_tenths,
            after_damage_tenths=after_damage_tenths,
        ):
            return {
                "kind": "ecological_resource_changed",
                "resource_id": resource_id.value,
                "before_damage_tenths": before_damage_tenths,
                "after_damage_tenths": after_damage_tenths,
            }
        case ResourcePressureRecorded(
            resource_id=resource_id,
            start_tenths=start_tenths,
            post_action_tenths=post_action_tenths,
            healthy_potential_tenths=healthy_potential_tenths,
            effective_potential_tenths=effective_potential_tenths,
            damage_threshold_tenths=damage_threshold_tenths,
            before_damage_tenths=before_damage_tenths,
            after_damage_tenths=after_damage_tenths,
            regenerated_tenths=regenerated_tenths,
        ):
            return {
                "kind": "resource_pressure_recorded",
                "resource_id": resource_id.value,
                "start_tenths": start_tenths,
                "post_action_tenths": post_action_tenths,
                "healthy_potential_tenths": healthy_potential_tenths,
                "effective_potential_tenths": effective_potential_tenths,
                "damage_threshold_tenths": damage_threshold_tenths,
                "before_damage_tenths": before_damage_tenths,
                "after_damage_tenths": after_damage_tenths,
                "regenerated_tenths": regenerated_tenths,
            }
        case DisasterResolved(
            rule_id=rule_id,
            disaster_kind=disaster_kind,
            origin=origin,
            target=target,
            outcome=outcome,
            effect=effect,
        ):
            from world.disasters import DisasterKind, DisasterOrigin

            if type(target) is DisasterResourceTargetView:
                target_payload: dict[str, object] = {
                    "type": "resource",
                    "resource_id": target.resource_id.value,
                }
            elif type(target) is DisasterInfrastructureTargetView:
                target_payload = {
                    "type": "infrastructure",
                    "location_id": target.location_id.value,
                    "endpoint_location_id": (
                        None
                        if target.endpoint_location_id is None
                        else target.endpoint_location_id.value
                    ),
                    "infrastructure_kind": target.infrastructure_kind.value,
                }
            elif type(target) is DisasterLocationTargetView:
                target_payload = {
                    "type": "location",
                    "location_id": target.location_id.value,
                }
            else:
                raise DomainSerializationError("invalid_fields", "$.details.target")
            if effect is None:
                effect_payload: dict[str, object] | None = None
            elif type(effect) is DisasterStockEffectRecord:
                effect_payload = {
                    "type": "stock",
                    "quantity_before_tenths": effect.quantity_before_tenths,
                    "quantity_after_tenths": effect.quantity_after_tenths,
                    "damage_before_tenths": effect.damage_before_tenths,
                    "damage_after_tenths": effect.damage_after_tenths,
                }
            elif type(effect) is DisasterInfrastructureEffectRecord:
                effect_payload = {
                    "type": "infrastructure",
                    "asset_id": effect.asset_id.value,
                }
            elif type(effect) is DisasterSurgeEffectRecord:
                effect_payload = {
                    "type": "surge",
                    "additional_latent_count": effect.additional_latent_count,
                }
            else:
                raise DomainSerializationError("invalid_fields", "$.details.effect")
            return {
                "kind": "disaster_resolved",
                "rule_id": rule_id,
                "disaster_kind": disaster_kind.value
                if type(disaster_kind) is DisasterKind
                else str(disaster_kind),
                "origin": origin.value
                if type(origin) is DisasterOrigin
                else str(origin),
                "target": target_payload,
                "outcome": outcome.value
                if type(outcome) is DisasterOutcome
                else str(outcome),
                "effect": effect_payload,
            }
        case Searched(
            target_id=target_id,
            success=success,
            created_item_id=created_item_id,
            extracted_quantity=extracted_quantity,
            resulting_resource_quantity=resulting_resource_quantity,
        ):
            payload = {
                "kind": "search",
                "target_id": None if target_id is None else target_id.value,
            }
            if success is not None:
                payload["success"] = success
            if created_item_id is not None:
                payload["created_item_id"] = created_item_id.value
            if extracted_quantity is not None:
                payload["extracted_quantity"] = extracted_quantity
            if resulting_resource_quantity is not None:
                payload["resulting_resource_quantity"] = resulting_resource_quantity
            return payload
        case Taken(item_id=item_id, resulting_holder_id=resulting_holder_id):
            payload = {"item_id": item_id.value, "kind": "take"}
            if resulting_holder_id is not None:
                payload["resulting_holder_id"] = resulting_holder_id.value
            return payload
        case Dropped(item_id=item_id, resulting_location_id=resulting_location_id):
            payload = {"item_id": item_id.value, "kind": "drop"}
            if resulting_location_id is not None:
                payload["resulting_location_id"] = resulting_location_id.value
            return payload
        case Given(
            recipient_id=recipient_id,
            item_id=item_id,
            resulting_holder_id=resulting_holder_id,
        ):
            payload = {
                "item_id": item_id.value,
                "kind": "give",
                "recipient_id": recipient_id.value,
            }
            if resulting_holder_id is not None:
                payload["resulting_holder_id"] = resulting_holder_id.value
            return payload
        case Eaten(
            item_id=item_id,
            hunger_delta=hunger_delta,
            resulting_hunger=resulting_hunger,
        ):
            payload = {"item_id": item_id.value, "kind": "eat"}
            if hunger_delta is not None:
                payload["hunger_delta"] = hunger_delta
            if resulting_hunger is not None:
                payload["resulting_hunger"] = resulting_hunger
            return payload
        case Drunk(
            source_id=source_id,
            consumed_item=consumed_item,
            quantity_delta=quantity_delta,
            resulting_resource_quantity=resulting_resource_quantity,
            thirst_delta=thirst_delta,
            resulting_thirst=resulting_thirst,
        ):
            payload = {"kind": "drink", "source_id": source_id.value}
            if consumed_item is not None:
                payload["consumed_item"] = consumed_item
            if quantity_delta is not None:
                payload["quantity_delta"] = quantity_delta
            if resulting_resource_quantity is not None:
                payload["resulting_resource_quantity"] = resulting_resource_quantity
            if thirst_delta is not None:
                payload["thirst_delta"] = thirst_delta
            if resulting_thirst is not None:
                payload["resulting_thirst"] = resulting_thirst
            return payload
        case Slept(fatigue_delta=fatigue_delta, resulting_fatigue=resulting_fatigue):
            payload = {"kind": "sleep"}
            if fatigue_delta is not None:
                payload["fatigue_delta"] = fatigue_delta
            if resulting_fatigue is not None:
                payload["resulting_fatigue"] = resulting_fatigue
            return payload
        case Talked(recipient_id=recipient_id, utterance=utterance):
            return {
                "kind": "talk",
                "recipient_id": recipient_id.value,
                "utterance": _encode_structured_utterance(utterance),
            }
        case Asked(recipient_id=recipient_id, utterance=utterance):
            return {
                "kind": "ask",
                "recipient_id": recipient_id.value,
                "utterance": _encode_structured_utterance(utterance),
            }
        case Told(recipient_id=recipient_id, utterance=utterance):
            return {
                "kind": "tell",
                "recipient_id": recipient_id.value,
                "utterance": _encode_structured_utterance(utterance),
            }
        case Helped(
            target_id=target_id,
            health_delta=health_delta,
            resulting_target_health=resulting_target_health,
            helper_fatigue_delta=helper_fatigue_delta,
            resulting_helper_fatigue=resulting_helper_fatigue,
        ):
            payload = {"kind": "help", "target_id": target_id.value}
            if health_delta is not None:
                payload["health_delta"] = health_delta
            if resulting_target_health is not None:
                payload["resulting_target_health"] = resulting_target_health
            if helper_fatigue_delta is not None:
                payload["helper_fatigue_delta"] = helper_fatigue_delta
            if resulting_helper_fatigue is not None:
                payload["resulting_helper_fatigue"] = resulting_helper_fatigue
            return payload
        case Fed(
            target_id=target_id,
            item_id=item_id,
            item_kind=item_kind,
            hunger_delta=hunger_delta,
            thirst_delta=thirst_delta,
            resulting_target_hunger=resulting_target_hunger,
            resulting_target_thirst=resulting_target_thirst,
        ):
            payload = {
                "kind": "feed",
                "target_id": target_id.value,
                "item_id": item_id.value,
                "item_kind": item_kind,
            }
            if hunger_delta is not None:
                payload["hunger_delta"] = hunger_delta
            if thirst_delta is not None:
                payload["thirst_delta"] = thirst_delta
            if resulting_target_hunger is not None:
                payload["resulting_target_hunger"] = resulting_target_hunger
            if resulting_target_thirst is not None:
                payload["resulting_target_thirst"] = resulting_target_thirst
            return payload
        case Transported(
            target_id=target_id,
            destination_id=destination_id,
            origin_location_id=origin_location_id,
            helper_fatigue_delta=helper_fatigue_delta,
            resulting_helper_fatigue=resulting_helper_fatigue,
        ):
            payload = {
                "kind": "transport",
                "target_id": target_id.value,
                "destination_id": destination_id.value,
            }
            if origin_location_id is not None:
                payload["origin_location_id"] = origin_location_id.value
            if helper_fatigue_delta is not None:
                payload["helper_fatigue_delta"] = helper_fatigue_delta
            if resulting_helper_fatigue is not None:
                payload["resulting_helper_fatigue"] = resulting_helper_fatigue
            return payload
        case Attacked(
            target_id=target_id,
            hit=hit,
            damage=damage,
            resulting_target_health=resulting_target_health,
        ):
            payload = {"kind": "attack", "target_id": target_id.value}
            if hit is not None:
                payload["hit"] = hit
            if damage is not None:
                payload["damage"] = damage
            if resulting_target_health is not None:
                payload["resulting_target_health"] = resulting_target_health
            return payload
        case Fled(
            threat_id=threat_id,
            success=success,
            destination_id=destination_id,
            fatigue_delta=fatigue_delta,
            resulting_fatigue=resulting_fatigue,
        ):
            payload = {
                "kind": "flee",
                "threat_id": None if threat_id is None else threat_id.value,
            }
            if success is not None:
                payload["success"] = success
            if destination_id is not None:
                payload["destination_id"] = destination_id.value
            if fatigue_delta is not None:
                payload["fatigue_delta"] = fatigue_delta
            if resulting_fatigue is not None:
                payload["resulting_fatigue"] = resulting_fatigue
            return payload
        case Waited():
            return {"kind": "wait"}
        case WeatherChanged(location_id=location_id, condition=condition):
            return {
                "condition": condition.value,
                "kind": "weather_changed",
                "location_id": location_id.value,
            }
        case ResourceRegenerated(
            resource_id=resource_id,
            quantity_delta=quantity_delta,
            resulting_quantity=resulting_quantity,
        ):
            return {
                "kind": "resource_regenerated",
                "quantity_delta": quantity_delta,
                "resource_id": resource_id.value,
                "resulting_quantity": resulting_quantity,
            }
        case NeedsApplied(
            body_id=body_id,
            resulting_hunger=resulting_hunger,
            resulting_thirst=resulting_thirst,
            resulting_fatigue=resulting_fatigue,
            health_delta=health_delta,
            resulting_health=resulting_health,
        ):
            return {
                "body_id": body_id.value,
                "health_delta": health_delta,
                "kind": "needs_applied",
                "resulting_fatigue": resulting_fatigue,
                "resulting_health": resulting_health,
                "resulting_hunger": resulting_hunger,
                "resulting_thirst": resulting_thirst,
            }
        case ExposureApplied(
            body_id=body_id,
            ambient_celsius=ambient_celsius,
            resulting_temperature=resulting_temperature,
            health_delta=health_delta,
            resulting_health=resulting_health,
        ):
            return {
                "ambient_celsius": ambient_celsius,
                "body_id": body_id.value,
                "health_delta": health_delta,
                "kind": "exposure_applied",
                "resulting_health": resulting_health,
                "resulting_temperature": resulting_temperature,
            }
        case Died(
            body_id=body_id,
            death_cause=death_cause,
            resulting_life_status=resulting_life_status,
        ):
            return {
                "body_id": body_id.value,
                "death_cause": death_cause.value,
                "kind": "died",
                "resulting_life_status": resulting_life_status.value,
            }
        case ResourceHarvested(
            recipe_id=recipe_id,
            resource_id=resource_id,
            success=success,
            duration_ticks=duration_ticks,
            resulting_resource_quantity=resulting_resource_quantity,
            created_item_id=created_item_id,
        ):
            payload = {
                "duration_ticks": duration_ticks,
                "kind": "resource_harvested",
                "recipe_id": recipe_id.value,
                "resource_id": resource_id.value,
                "resulting_resource_quantity": resulting_resource_quantity,
                "success": success,
            }
            if created_item_id is not None:
                payload["created_item_id"] = created_item_id.value
            return payload
        case CraftStarted(
            recipe_id=recipe_id,
            success=success,
            duration_ticks=duration_ticks,
            consumed_item_ids=consumed_item_ids,
        ):
            return {
                "consumed_item_ids": [item_id.value for item_id in consumed_item_ids],
                "duration_ticks": duration_ticks,
                "kind": "craft_started",
                "recipe_id": recipe_id.value,
                "success": success,
            }
        case ItemCrafted(
            recipe_id=recipe_id,
            created_item_id=created_item_id,
            resulting_holder_id=resulting_holder_id,
            duration_ticks=duration_ticks,
            success=success,
        ):
            return {
                "created_item_id": created_item_id.value,
                "duration_ticks": duration_ticks,
                "kind": "item_crafted",
                "recipe_id": recipe_id.value,
                "resulting_holder_id": resulting_holder_id.value,
                "success": success,
            }
        case StructureBuilt(
            recipe_id=recipe_id,
            structure_id=structure_id,
            location_id=location_id,
            resulting_integrity=resulting_integrity,
            duration_ticks=duration_ticks,
            consumed_item_id=consumed_item_id,
            success=success,
        ):
            return {
                "consumed_item_id": consumed_item_id.value,
                "duration_ticks": duration_ticks,
                "kind": "structure_built",
                "location_id": location_id.value,
                "recipe_id": recipe_id.value,
                "resulting_integrity": resulting_integrity,
                "structure_id": structure_id.value,
                "success": success,
            }
        case StructureRepaired(
            recipe_id=recipe_id,
            structure_id=structure_id,
            resulting_integrity=resulting_integrity,
            duration_ticks=duration_ticks,
            consumed_item_id=consumed_item_id,
            success=success,
        ):
            return {
                "consumed_item_id": consumed_item_id.value,
                "duration_ticks": duration_ticks,
                "kind": "structure_repaired",
                "recipe_id": recipe_id.value,
                "resulting_integrity": resulting_integrity,
                "structure_id": structure_id.value,
                "success": success,
            }
        case ItemStored(
            recipe_id=recipe_id,
            structure_id=structure_id,
            resulting_stored_quantity=resulting_stored_quantity,
            duration_ticks=duration_ticks,
            consumed_item_id=consumed_item_id,
            success=success,
        ):
            return {
                "consumed_item_id": consumed_item_id.value,
                "duration_ticks": duration_ticks,
                "kind": "item_stored",
                "recipe_id": recipe_id.value,
                "resulting_stored_quantity": resulting_stored_quantity,
                "structure_id": structure_id.value,
                "success": success,
            }
        case SeasonChanged(season=season):
            return {"kind": "season_changed", "season": season.value}
        case TemperatureBandChanged(location_id=location_id, band=band):
            return {
                "band": band.value,
                "kind": "temperature_band_changed",
                "location_id": location_id.value,
            }
        case ResourceNodeDepleted(
            resource_id=resource_id,
            resulting_quantity=resulting_quantity,
        ):
            return {
                "kind": "resource_node_depleted",
                "resource_id": resource_id.value,
                "resulting_quantity": resulting_quantity,
            }
        case ResourceNodeRecovered(
            resource_id=resource_id,
            resulting_quantity=resulting_quantity,
        ):
            return {
                "kind": "resource_node_recovered",
                "resource_id": resource_id.value,
                "resulting_quantity": resulting_quantity,
            }
        case EnvironmentalHazardStarted(
            location_id=location_id,
            hazard_kind=hazard_kind,
            duration_ticks=duration_ticks,
            remaining_ticks=remaining_ticks,
        ):
            return {
                "duration_ticks": duration_ticks,
                "hazard_kind": hazard_kind.value,
                "kind": "environmental_hazard_started",
                "location_id": location_id.value,
                "remaining_ticks": remaining_ticks,
            }
        case EnvironmentalHazardEnded(
            location_id=location_id,
            hazard_kind=hazard_kind,
            remaining_ticks=remaining_ticks,
        ):
            return {
                "hazard_kind": hazard_kind.value,
                "kind": "environmental_hazard_ended",
                "location_id": location_id.value,
                "remaining_ticks": remaining_ticks,
            }
        case ArtifactCreated(
            artifact_id=artifact_id,
            artifact_kind=artifact_kind,
            author_id=author_id,
            content_revision=content_revision,
            resulting_location_id=resulting_location_id,
            resulting_holder_id=resulting_holder_id,
            success=success,
        ):
            payload = {
                "artifact_id": artifact_id.value,
                "artifact_kind": artifact_kind.value,
                "author_id": author_id.value,
                "content_revision": content_revision,
                "kind": "artifact_created",
                "success": success,
            }
            if resulting_location_id is not None:
                payload["resulting_location_id"] = resulting_location_id.value
            if resulting_holder_id is not None:
                payload["resulting_holder_id"] = resulting_holder_id.value
            return payload
        case ArtifactModified(
            artifact_id=artifact_id,
            artifact_kind=artifact_kind,
            content_revision=content_revision,
            resulting_location_id=resulting_location_id,
            resulting_holder_id=resulting_holder_id,
            success=success,
        ):
            payload = {
                "artifact_id": artifact_id.value,
                "artifact_kind": artifact_kind.value,
                "content_revision": content_revision,
                "kind": "artifact_modified",
                "success": success,
            }
            if resulting_location_id is not None:
                payload["resulting_location_id"] = resulting_location_id.value
            if resulting_holder_id is not None:
                payload["resulting_holder_id"] = resulting_holder_id.value
            return payload
        case ArtifactMoved(
            artifact_id=artifact_id,
            artifact_kind=artifact_kind,
            content_revision=content_revision,
            resulting_location_id=resulting_location_id,
            resulting_holder_id=resulting_holder_id,
            success=success,
        ):
            payload = {
                "artifact_id": artifact_id.value,
                "artifact_kind": artifact_kind.value,
                "content_revision": content_revision,
                "kind": "artifact_moved",
                "success": success,
            }
            if resulting_location_id is not None:
                payload["resulting_location_id"] = resulting_location_id.value
            if resulting_holder_id is not None:
                payload["resulting_holder_id"] = resulting_holder_id.value
            return payload
        case ArtifactDestroyed(
            artifact_id=artifact_id,
            artifact_kind=artifact_kind,
            content_revision=content_revision,
            success=success,
            tombstone=tombstone,
            integrity=integrity,
        ):
            payload = {
                "artifact_id": artifact_id.value,
                "artifact_kind": artifact_kind.value,
                "content_revision": content_revision,
                "kind": "artifact_destroyed",
                "success": success,
            }
            if tombstone or integrity is not None:
                payload["tombstone"] = tombstone
                if integrity is not None:
                    payload["integrity"] = integrity
            return payload
        case ArtifactCopied(
            child_artifact_id=child_artifact_id,
            parent_artifact_id=parent_artifact_id,
            source_artifact_id=source_artifact_id,
            fidelity_mode=fidelity_mode,
            copy_generation=copy_generation,
            content_revision=content_revision,
            record_genre=record_genre,
            success=success,
        ):
            return {
                "child_artifact_id": child_artifact_id.value,
                "content_revision": content_revision,
                "copy_generation": copy_generation,
                "fidelity_mode": fidelity_mode,
                "kind": "artifact_copied",
                "parent_artifact_id": parent_artifact_id.value,
                "record_genre": record_genre,
                "source_artifact_id": source_artifact_id.value,
                "success": success,
            }
        case ArtifactAnnotated(
            artifact_id=artifact_id,
            annotation_revisions=annotation_revisions,
            content_revision=content_revision,
            integrity=integrity,
            success=success,
        ):
            return {
                "annotation_revisions": annotation_revisions,
                "artifact_id": artifact_id.value,
                "content_revision": content_revision,
                "integrity": integrity,
                "kind": "artifact_annotated",
                "success": success,
            }
        case ArtifactDamaged(
            artifact_id=artifact_id,
            prior_integrity=prior_integrity,
            next_integrity=next_integrity,
            lost_mark_count_delta=lost_mark_count_delta,
            content_revision=content_revision,
            success=success,
        ):
            return {
                "artifact_id": artifact_id.value,
                "content_revision": content_revision,
                "kind": "artifact_damaged",
                "lost_mark_count_delta": lost_mark_count_delta,
                "next_integrity": next_integrity,
                "prior_integrity": prior_integrity,
                "success": success,
            }
        case ArtifactPartiallyLost(
            artifact_id=artifact_id,
            marks_remaining=marks_remaining,
            lost_mark_count=lost_mark_count,
            content_revision=content_revision,
            integrity=integrity,
            success=success,
        ):
            return {
                "artifact_id": artifact_id.value,
                "content_revision": content_revision,
                "integrity": integrity,
                "kind": "artifact_partially_lost",
                "lost_mark_count": lost_mark_count,
                "marks_remaining": marks_remaining,
                "success": success,
            }
        case AgentCreated(
            body_id=body_id,
            agent_id=agent_id,
            generation_index=generation_index,
            cohort_id=cohort_id,
            provenance=provenance,
            success=success,
        ):
            return {
                "agent_id": agent_id,
                "body_id": body_id.value,
                "cohort_id": cohort_id,
                "generation_index": generation_index,
                "kind": "agent_created",
                "provenance": provenance,
                "success": success,
            }
        case AgentEnteredWorld(
            body_id=body_id,
            agent_id=agent_id,
            location_id=location_id,
            entry_tick=entry_tick,
            success=success,
        ):
            return {
                "agent_id": agent_id,
                "body_id": body_id.value,
                "entry_tick": entry_tick,
                "kind": "agent_entered_world",
                "location_id": location_id.value,
                "success": success,
            }
        case AgentInitializationRecorded(
            body_id=body_id,
            agent_id=agent_id,
            creation_reason=creation_reason,
            origin_refs=origin_refs,
            initial_conditions=initial_conditions,
            creation_config_id=creation_config_id,
            success=success,
        ):
            return {
                "agent_id": agent_id,
                "body_id": body_id.value,
                "creation_config_id": creation_config_id,
                "creation_reason": creation_reason,
                "initial_conditions": {
                    key: initial_conditions[key] for key in sorted(initial_conditions)
                },
                "kind": "agent_initialization_recorded",
                "origin_refs": [dict(ref) for ref in origin_refs],
                "success": success,
            }
        case LifecycleStageChanged(
            body_id=body_id,
            previous_stage=previous_stage,
            new_stage=new_stage,
            chronological_age=chronological_age,
            dependency_status=dependency_status,
            success=success,
        ):
            return {
                "body_id": body_id.value,
                "chronological_age": chronological_age,
                "dependency_status": dependency_status,
                "kind": "lifecycle_stage_changed",
                "new_stage": new_stage,
                "previous_stage": previous_stage,
                "success": success,
            }
        case KinshipEdgeRecorded(
            parent_agent_id=parent_agent_id,
            child_agent_id=child_agent_id,
            established_tick=established_tick,
            edge_id=edge_id,
            success=success,
        ):
            return {
                "child_agent_id": child_agent_id,
                "edge_id": edge_id,
                "established_tick": established_tick,
                "kind": "kinship_edge_recorded",
                "parent_agent_id": parent_agent_id,
                "success": success,
            }

        case RepositoryEstablished(
            repository_id=repository_id,
            location_id=location_id,
            structure_id=structure_id,
            founder_ids=founder_ids,
            access_mode=access_mode,
            established_tick=established_tick,
            success=success,
        ):
            return {
                "access_mode": access_mode,
                "established_tick": established_tick,
                "founder_ids": [founder.value for founder in founder_ids],
                "kind": "repository_established",
                "location_id": location_id.value,
                "repository_id": repository_id.value,
                "structure_id": None if structure_id is None else structure_id.value,
                "success": success,
            }
        case RepositoryMemberDeposited(
            repository_id=repository_id,
            artifact_id=artifact_id,
            member_count=member_count,
            actor_id=actor_id,
            success=success,
        ):
            return {
                "actor_id": actor_id.value,
                "artifact_id": artifact_id.value,
                "kind": "repository_member_deposited",
                "member_count": member_count,
                "repository_id": repository_id.value,
                "success": success,
            }
        case RepositoryMemberRetrieved(
            repository_id=repository_id,
            artifact_id=artifact_id,
            member_count=member_count,
            actor_id=actor_id,
            hold=hold,
            success=success,
        ):
            return {
                "actor_id": actor_id.value,
                "artifact_id": artifact_id.value,
                "hold": hold,
                "kind": "repository_member_retrieved",
                "member_count": member_count,
                "repository_id": repository_id.value,
                "success": success,
            }
        case RepositoryMaintained(
            repository_id=repository_id,
            mode=mode,
            prior_status=prior_status,
            next_status=next_status,
            last_maintained_tick=last_maintained_tick,
            success=success,
        ):
            return {
                "kind": "repository_maintained",
                "last_maintained_tick": last_maintained_tick,
                "mode": mode,
                "next_status": next_status,
                "prior_status": prior_status,
                "repository_id": repository_id.value,
                "success": success,
            }
        case RepositoryIndexed(
            repository_id=repository_id,
            index_entry_count=index_entry_count,
            revision_bump=revision_bump,
            success=success,
        ):
            return {
                "index_entry_count": index_entry_count,
                "kind": "repository_indexed",
                "repository_id": repository_id.value,
                "revision_bump": revision_bump,
                "success": success,
            }
        case RepositoryNeglected(
            repository_id=repository_id,
            neglect_streak=neglect_streak,
            prior_status=prior_status,
            next_status=next_status,
            index_entries_dropped=index_entries_dropped,
            success=success,
        ):
            return {
                "index_entries_dropped": index_entries_dropped,
                "kind": "repository_neglected",
                "neglect_streak": neglect_streak,
                "next_status": next_status,
                "prior_status": prior_status,
                "repository_id": repository_id.value,
                "success": success,
            }
        case ExperimentResolved(
            operator=operator,
            operand_a_id=operand_a_id,
            operand_b_id=operand_b_id,
            process_token=process_token,
            outcome_class=outcome_class,
            delta=delta,
            discovery_mode=discovery_mode,
            product_id=product_id,
            health_delta=health_delta,
            resulting_health=resulting_health,
            created_item_id=created_item_id,
        ):
            payload = {
                "delta": delta,
                "discovery_mode": discovery_mode,
                "health_delta": health_delta,
                "kind": "experiment_resolved",
                "operand_a_id": operand_a_id.value,
                "operator": operator,
                "outcome_class": outcome_class,
                "process_token": process_token,
                "product_id": product_id,
            }
            if operand_b_id is not None:
                payload["operand_b_id"] = operand_b_id.value
            if resulting_health is not None:
                payload["resulting_health"] = resulting_health
            if created_item_id is not None:
                payload["created_item_id"] = created_item_id.value
            return payload
        case CorpseCustodyOpened(
            body_id=body_id, location_id=location_id, item_ids=item_ids
        ):
            return {
                "body_id": body_id.value,
                "item_ids": [item.value for item in item_ids],
                "kind": "corpse_custody_opened",
                "location_id": location_id.value,
            }
        case TakenFromCorpse(
            item_id=item_id,
            source_body_id=source_body_id,
            resulting_holder_id=resulting_holder_id,
        ):
            return {
                "item_id": item_id.value,
                "kind": "taken_from_corpse",
                "resulting_holder_id": resulting_holder_id.value,
                "source_body_id": source_body_id.value,
            }
        case PossessionClaimAsserted(
            decedent_id=decedent_id, doctrine=doctrine, item_id=item_id
        ):
            payload = {
                "decedent_id": decedent_id.value,
                "doctrine": doctrine,
                "kind": "possession_claim_asserted",
            }
            if item_id is not None:
                payload["item_id"] = item_id.value
            return payload
        case CommitmentDeclared(
            actor_id=actor_id,
            counterparty_id=counterparty_id,
            commitment_kind=commitment_kind,
            act=act,
            owed_by=owed_by,
            service=service,
            quantity=quantity,
            due_kind=due_kind,
            item_kind=item_kind,
            due_tick=due_tick,
            now_item_kind=now_item_kind,
        ):
            payload = {
                "act": act,
                "actor_id": actor_id.value,
                "commitment_kind": commitment_kind,
                "counterparty_id": counterparty_id.value,
                "due_kind": due_kind,
                "kind": "commitment_declared",
                "owed_by": owed_by,
                "quantity": quantity,
                "service": service,
            }
            if item_kind is not None:
                payload["item_kind"] = item_kind
            if due_tick is not None:
                payload["due_tick"] = due_tick
            if now_item_kind is not None:
                payload["now_item_kind"] = now_item_kind
            return payload
        case (
            ExchangeProposed(
                actor_id=actor_id,
                counterparty_id=counterparty_id,
                act=act,
                give_item_ids=give_item_ids,
                take_item_ids=take_item_ids,
            )
            | ExchangeWithdrawn(
                actor_id=actor_id,
                counterparty_id=counterparty_id,
                act=act,
                give_item_ids=give_item_ids,
                take_item_ids=take_item_ids,
            )
        ):
            return {
                "act": act,
                "actor_id": actor_id.value,
                "counterparty_id": counterparty_id.value,
                "give_item_ids": [item.value for item in give_item_ids],
                "kind": details.kind,
                "take_item_ids": [item.value for item in take_item_ids],
            }
        case ExchangeCompleted(
            actor_id=actor_id,
            counterparty_id=counterparty_id,
            act=act,
            give_item_ids=give_item_ids,
            take_item_ids=take_item_ids,
            give_item_kinds=give_item_kinds,
            take_item_kinds=take_item_kinds,
        ):
            return {
                "act": act,
                "actor_id": actor_id.value,
                "counterparty_id": counterparty_id.value,
                "give_item_ids": [item.value for item in give_item_ids],
                "give_item_kinds": list(give_item_kinds),
                "kind": "exchange_completed",
                "take_item_ids": [item.value for item in take_item_ids],
                "take_item_kinds": list(take_item_kinds),
            }
        case ProjectCreated() as created:
            return _encode_project_or_public_details(created)
        case ProjectContributed() as contributed:
            return _encode_project_or_public_details(contributed)
        case ProjectShortage() as shortage:
            return _encode_project_or_public_details(shortage)
        case ProjectAbandoned() as abandoned:
            return _encode_project_or_public_details(abandoned)
        case ProjectCompleted() as completed_project:
            return _encode_project_or_public_details(completed_project)
        case PublicGoodBenefit() as benefit:
            return _encode_project_or_public_details(benefit)
        case PublicGoodMaintained() as maintained:
            return _encode_project_or_public_details(maintained)
        case PublicGoodOpposed() as opposed:
            return _encode_project_or_public_details(opposed)
        case _:
            raise DomainSerializationError("unsupported_type", "$")


def _decode_production_details(
    kind: str, fields: dict[str, Any], *, path: str
) -> object:
    """Decode replay-v6 production details. Exact keys only."""
    recipe_id = RecipeId(_str_field(fields, "recipe_id", path=path))
    duration = _int_field(fields, "duration_ticks", path=path)
    success = fields.get("success")
    if type(success) is not bool:
        raise DomainSerializationError("invalid_bool", f"{path}.success")
    if kind == "resource_harvested":
        allowed = {
            "duration_ticks",
            "recipe_id",
            "resource_id",
            "resulting_resource_quantity",
            "success",
        }
        if success:
            allowed = allowed | {"created_item_id"}
        if set(fields) != allowed:
            raise DomainSerializationError("invalid_fields", path)
        created = (
            EntityId(_str_field(fields, "created_item_id", path=path))
            if success
            else None
        )
        return ResourceHarvested(
            recipe_id,
            EntityId(_str_field(fields, "resource_id", path=path)),
            success,
            duration,
            _float_field(fields, "resulting_resource_quantity", path=path),
            created_item_id=created,
        )
    if kind == "craft_started":
        _require_keys(
            fields,
            {"consumed_item_ids", "duration_ticks", "recipe_id", "success"},
            path=path,
        )
        raw_ids = fields["consumed_item_ids"]
        if not isinstance(raw_ids, list):
            raise DomainSerializationError("invalid_array", f"{path}.consumed_item_ids")
        consumed = tuple(
            EntityId(_require_str_item(item, path=f"{path}.consumed_item_ids[{index}]"))
            for index, item in enumerate(raw_ids)
        )
        return CraftStarted(recipe_id, success, duration, consumed)
    if kind == "item_crafted":
        _require_keys(
            fields,
            {
                "created_item_id",
                "duration_ticks",
                "recipe_id",
                "resulting_holder_id",
                "success",
            },
            path=path,
        )
        return ItemCrafted(
            recipe_id,
            EntityId(_str_field(fields, "created_item_id", path=path)),
            EntityId(_str_field(fields, "resulting_holder_id", path=path)),
            duration,
            success,
        )
    if kind == "structure_built":
        _require_keys(
            fields,
            {
                "consumed_item_id",
                "duration_ticks",
                "location_id",
                "recipe_id",
                "resulting_integrity",
                "structure_id",
                "success",
            },
            path=path,
        )
        return StructureBuilt(
            recipe_id,
            EntityId(_str_field(fields, "structure_id", path=path)),
            EntityId(_str_field(fields, "location_id", path=path)),
            _float_field(fields, "resulting_integrity", path=path),
            duration,
            EntityId(_str_field(fields, "consumed_item_id", path=path)),
            success,
        )
    if kind == "structure_repaired":
        _require_keys(
            fields,
            {
                "consumed_item_id",
                "duration_ticks",
                "recipe_id",
                "resulting_integrity",
                "structure_id",
                "success",
            },
            path=path,
        )
        return StructureRepaired(
            recipe_id,
            EntityId(_str_field(fields, "structure_id", path=path)),
            _float_field(fields, "resulting_integrity", path=path),
            duration,
            EntityId(_str_field(fields, "consumed_item_id", path=path)),
            success,
        )
    _require_keys(
        fields,
        {
            "consumed_item_id",
            "duration_ticks",
            "recipe_id",
            "resulting_stored_quantity",
            "structure_id",
            "success",
        },
        path=path,
    )
    return ItemStored(
        recipe_id,
        EntityId(_str_field(fields, "structure_id", path=path)),
        _int_field(fields, "resulting_stored_quantity", path=path),
        duration,
        EntityId(_str_field(fields, "consumed_item_id", path=path)),
        success,
    )


def _decode_environment_details(
    kind: str, fields: dict[str, Any], *, path: str
) -> object:
    """Decode replay-v7 environment details. Exact keys only."""
    if kind == "season_changed":
        _require_keys(fields, {"season"}, path=path)
        return SeasonChanged(Season(_str_field(fields, "season", path=path)))
    if kind == "temperature_band_changed":
        _require_keys(fields, {"band", "location_id"}, path=path)
        return TemperatureBandChanged(
            EntityId(_str_field(fields, "location_id", path=path)),
            TemperatureBand(_str_field(fields, "band", path=path)),
        )
    if kind == "resource_node_depleted":
        _require_keys(fields, {"resource_id", "resulting_quantity"}, path=path)
        return ResourceNodeDepleted(
            EntityId(_str_field(fields, "resource_id", path=path)),
            _float_field(fields, "resulting_quantity", path=path),
        )
    if kind == "resource_node_recovered":
        _require_keys(fields, {"resource_id", "resulting_quantity"}, path=path)
        return ResourceNodeRecovered(
            EntityId(_str_field(fields, "resource_id", path=path)),
            _float_field(fields, "resulting_quantity", path=path),
        )
    if kind == "environmental_hazard_started":
        _require_keys(
            fields,
            {"duration_ticks", "hazard_kind", "location_id", "remaining_ticks"},
            path=path,
        )
        return EnvironmentalHazardStarted(
            EntityId(_str_field(fields, "location_id", path=path)),
            HazardKind(_str_field(fields, "hazard_kind", path=path)),
            _int_field(fields, "duration_ticks", path=path),
            _int_field(fields, "remaining_ticks", path=path),
        )
    _require_keys(
        fields,
        {"hazard_kind", "location_id", "remaining_ticks"},
        path=path,
    )
    return EnvironmentalHazardEnded(
        EntityId(_str_field(fields, "location_id", path=path)),
        HazardKind(_str_field(fields, "hazard_kind", path=path)),
        _int_field(fields, "remaining_ticks", path=path),
    )


def _decode_artifact_placement(
    fields: dict[str, Any], *, path: str
) -> tuple[EntityId | None, EntityId | None]:
    has_location = "resulting_location_id" in fields
    has_holder = "resulting_holder_id" in fields
    if has_location == has_holder:
        raise DomainSerializationError("invalid_fields", path)
    if has_location:
        return EntityId(_str_field(fields, "resulting_location_id", path=path)), None
    return None, EntityId(_str_field(fields, "resulting_holder_id", path=path))


def _decode_artifact_details(kind: str, fields: dict[str, Any], *, path: str) -> object:
    """Decode replay-v8 artifact details. Exact keys only."""
    success = fields.get("success")
    if type(success) is not bool:
        raise DomainSerializationError("invalid_bool", f"{path}.success")
    if kind == "artifact_destroyed":
        base = {"artifact_id", "artifact_kind", "content_revision", "success"}
        allowed = base | {"tombstone", "integrity"}
        if set(fields) - allowed or not base.issubset(fields):
            raise DomainSerializationError("invalid_fields", path)
        tombstone = fields.get("tombstone", False)
        if type(tombstone) is not bool:
            raise DomainSerializationError("invalid_bool", f"{path}.tombstone")
        integrity = fields.get("integrity")
        if integrity is not None and type(integrity) is not str:
            raise DomainSerializationError("invalid_string", f"{path}.integrity")
        return ArtifactDestroyed(
            EntityId(_str_field(fields, "artifact_id", path=path)),
            ArtifactKind(_str_field(fields, "artifact_kind", path=path)),
            _int_field(fields, "content_revision", path=path),
            success,
            tombstone=tombstone,
            integrity=integrity,
        )
    if kind == "artifact_copied":
        _require_keys(
            fields,
            {
                "child_artifact_id",
                "parent_artifact_id",
                "source_artifact_id",
                "fidelity_mode",
                "copy_generation",
                "content_revision",
                "record_genre",
                "success",
            },
            path=path,
        )
        return ArtifactCopied(
            EntityId(_str_field(fields, "child_artifact_id", path=path)),
            EntityId(_str_field(fields, "parent_artifact_id", path=path)),
            EntityId(_str_field(fields, "source_artifact_id", path=path)),
            _str_field(fields, "fidelity_mode", path=path),
            _int_field(fields, "copy_generation", path=path),
            _int_field(fields, "content_revision", path=path),
            _str_field(fields, "record_genre", path=path),
            success,
        )
    if kind == "artifact_annotated":
        _require_keys(
            fields,
            {
                "artifact_id",
                "annotation_revisions",
                "content_revision",
                "integrity",
                "success",
            },
            path=path,
        )
        return ArtifactAnnotated(
            EntityId(_str_field(fields, "artifact_id", path=path)),
            _int_field(fields, "annotation_revisions", path=path),
            _int_field(fields, "content_revision", path=path),
            _str_field(fields, "integrity", path=path),
            success,
        )
    if kind == "artifact_damaged":
        _require_keys(
            fields,
            {
                "artifact_id",
                "prior_integrity",
                "next_integrity",
                "lost_mark_count_delta",
                "content_revision",
                "success",
            },
            path=path,
        )
        return ArtifactDamaged(
            EntityId(_str_field(fields, "artifact_id", path=path)),
            _str_field(fields, "prior_integrity", path=path),
            _str_field(fields, "next_integrity", path=path),
            _int_field(fields, "lost_mark_count_delta", path=path),
            _int_field(fields, "content_revision", path=path),
            success,
        )
    if kind == "artifact_partially_lost":
        _require_keys(
            fields,
            {
                "artifact_id",
                "marks_remaining",
                "lost_mark_count",
                "content_revision",
                "integrity",
                "success",
            },
            path=path,
        )
        return ArtifactPartiallyLost(
            EntityId(_str_field(fields, "artifact_id", path=path)),
            _int_field(fields, "marks_remaining", path=path),
            _int_field(fields, "lost_mark_count", path=path),
            _int_field(fields, "content_revision", path=path),
            _str_field(fields, "integrity", path=path),
            success,
        )
    location_id: EntityId | None
    holder_id: EntityId | None
    if kind == "artifact_created":
        base = {
            "artifact_id",
            "artifact_kind",
            "author_id",
            "content_revision",
            "success",
        }
        allowed = base | {"resulting_location_id", "resulting_holder_id"}
        if set(fields) - allowed or not base.issubset(fields):
            raise DomainSerializationError("invalid_fields", path)
        location_id, holder_id = _decode_artifact_placement(fields, path=path)
        return ArtifactCreated(
            EntityId(_str_field(fields, "artifact_id", path=path)),
            ArtifactKind(_str_field(fields, "artifact_kind", path=path)),
            EntityId(_str_field(fields, "author_id", path=path)),
            _int_field(fields, "content_revision", path=path),
            resulting_location_id=location_id,
            resulting_holder_id=holder_id,
            success=success,
        )
    base = {"artifact_id", "artifact_kind", "content_revision", "success"}
    allowed = base | {"resulting_location_id", "resulting_holder_id"}
    if set(fields) - allowed or not base.issubset(fields):
        raise DomainSerializationError("invalid_fields", path)
    location_id, holder_id = _decode_artifact_placement(fields, path=path)
    artifact_id = EntityId(_str_field(fields, "artifact_id", path=path))
    artifact_kind = ArtifactKind(_str_field(fields, "artifact_kind", path=path))
    content_revision = _int_field(fields, "content_revision", path=path)
    if kind == "artifact_modified":
        return ArtifactModified(
            artifact_id,
            artifact_kind,
            content_revision,
            resulting_location_id=location_id,
            resulting_holder_id=holder_id,
            success=success,
        )
    return ArtifactMoved(
        artifact_id,
        artifact_kind,
        content_revision,
        resulting_location_id=location_id,
        resulting_holder_id=holder_id,
        success=success,
    )


def _decode_lifecycle_details(
    kind: str, fields: dict[str, Any], *, path: str
) -> object:
    success = fields.get("success")
    if type(success) is not bool:
        raise DomainSerializationError("invalid_bool", f"{path}.success")
    if kind == "agent_created":
        _require_keys(
            fields,
            {
                "agent_id",
                "body_id",
                "cohort_id",
                "generation_index",
                "provenance",
                "success",
            },
            path=path,
        )
        return AgentCreated(
            EntityId(_str_field(fields, "body_id", path=path)),
            _str_field(fields, "agent_id", path=path),
            _int_field(fields, "generation_index", path=path),
            _str_field(fields, "cohort_id", path=path),
            _str_field(fields, "provenance", path=path),
            success,
        )
    if kind == "agent_entered_world":
        _require_keys(
            fields,
            {
                "agent_id",
                "body_id",
                "entry_tick",
                "location_id",
                "success",
            },
            path=path,
        )
        return AgentEnteredWorld(
            EntityId(_str_field(fields, "body_id", path=path)),
            _str_field(fields, "agent_id", path=path),
            EntityId(_str_field(fields, "location_id", path=path)),
            _int_field(fields, "entry_tick", path=path),
            success,
        )
    if kind == "agent_initialization_recorded":
        _require_keys(
            fields,
            {
                "agent_id",
                "body_id",
                "creation_config_id",
                "creation_reason",
                "initial_conditions",
                "origin_refs",
                "success",
            },
            path=path,
        )
        origin_raw = fields["origin_refs"]
        if not isinstance(origin_raw, list):
            raise DomainSerializationError("invalid_array", f"{path}.origin_refs")
        refs: list[dict[str, object]] = []
        for index, item in enumerate(origin_raw):
            if not isinstance(item, dict):
                raise DomainSerializationError(
                    "invalid_object", f"{path}.origin_refs[{index}]"
                )
            refs.append(dict(item))
        conditions_raw = fields["initial_conditions"]
        if not isinstance(conditions_raw, dict):
            raise DomainSerializationError(
                "invalid_object", f"{path}.initial_conditions"
            )
        return AgentInitializationRecorded(
            EntityId(_str_field(fields, "body_id", path=path)),
            _str_field(fields, "agent_id", path=path),
            _str_field(fields, "creation_reason", path=path),
            tuple(refs),
            dict(conditions_raw),
            _str_field(fields, "creation_config_id", path=path),
            success,
        )
    if kind == "kinship_edge_recorded":
        _require_keys(
            fields,
            {
                "child_agent_id",
                "edge_id",
                "established_tick",
                "parent_agent_id",
                "success",
            },
            path=path,
        )
        return KinshipEdgeRecorded(
            _str_field(fields, "parent_agent_id", path=path),
            _str_field(fields, "child_agent_id", path=path),
            _int_field(fields, "established_tick", path=path),
            _str_field(fields, "edge_id", path=path),
            success,
        )
    _require_keys(
        fields,
        {
            "body_id",
            "chronological_age",
            "dependency_status",
            "new_stage",
            "previous_stage",
            "success",
        },
        path=path,
    )
    return LifecycleStageChanged(
        EntityId(_str_field(fields, "body_id", path=path)),
        _str_field(fields, "previous_stage", path=path),
        _str_field(fields, "new_stage", path=path),
        _int_field(fields, "chronological_age", path=path),
        _str_field(fields, "dependency_status", path=path),
        success,
    )


def _decode_event_details(
    data: dict[str, Any],
    *,
    path: str,
    schema_version: int | None = None,
    speaker_id: EntityId | None = None,
    event_id: str | None = None,
) -> object:
    if "kind" not in data or not isinstance(data["kind"], str):
        raise DomainSerializationError("invalid_fields", path)
    kind = data["kind"]
    fields = {key: value for key, value in data.items() if key != "kind"}
    try:
        if kind == "measurement_taken":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V24,
                EVENT_SCHEMA_REPLAY_V25,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            if set(fields) != {
                "reading",
                "instrument_before",
                "instrument_after",
            }:
                raise DomainSerializationError("invalid_fields", path)
            try:
                return MeasurementTaken(
                    reading=decode_measurement_reading(
                        fields["reading"], path=f"{path}.reading"
                    ),
                    instrument_before=decode_instrument_state(
                        fields["instrument_before"],
                        path=f"{path}.instrument_before",
                    ),
                    instrument_after=decode_instrument_state(
                        fields["instrument_after"],
                        path=f"{path}.instrument_after",
                    ),
                )
            except MeasurementSerializationError as exc:
                raise DomainSerializationError(exc.code, exc.path) from exc
        if kind == "instrument_calibrated":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V24,
                EVENT_SCHEMA_REPLAY_V25,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            allowed = {
                "reference_id",
                "reference_unit",
                "nominal_value_milli",
                "reference_display_milli",
                "instrument_before",
                "instrument_after",
            }
            if set(fields) != allowed:
                raise DomainSerializationError("invalid_fields", path)
            try:
                from simulation.measurement_serialization import (
                    decode_measurement_unit,
                )

                return InstrumentCalibrated(
                    reference_id=EntityId(
                        _str_field(fields, "reference_id", path=path)
                    ),
                    reference_unit=decode_measurement_unit(
                        fields["reference_unit"], path=f"{path}.reference_unit"
                    ),
                    nominal_value_milli=_int_field(
                        fields, "nominal_value_milli", path=path
                    ),
                    reference_display_milli=_int_field(
                        fields, "reference_display_milli", path=path
                    ),
                    instrument_before=decode_instrument_state(
                        fields["instrument_before"],
                        path=f"{path}.instrument_before",
                    ),
                    instrument_after=decode_instrument_state(
                        fields["instrument_after"],
                        path=f"{path}.instrument_after",
                    ),
                )
            except MeasurementSerializationError as exc:
                raise DomainSerializationError(exc.code, exc.path) from exc
        if kind == "disease_state_changed":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V24,
                EVENT_SCHEMA_REPLAY_V25,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            if set(fields) != {"body_id", "before", "after"}:
                raise DomainSerializationError("invalid_fields", path)

            def _decode_row(raw: object, *, row_path: str) -> DiseaseRowView | None:
                if raw is None:
                    return None
                if not isinstance(raw, dict):
                    raise DomainSerializationError("invalid_object", row_path)
                allowed = {"phase", "due_tick", "symptomatic"}
                if "phase" not in raw or not set(raw) <= allowed:
                    raise DomainSerializationError("invalid_fields", row_path)
                phase = raw["phase"]
                if phase not in {"latent", "active", "immune"}:
                    raise DomainSerializationError("invalid_string", row_path)
                return DiseaseRowView(
                    phase=cast(Literal["latent", "active", "immune"], phase),
                    due_tick=raw.get("due_tick"),
                    symptomatic=raw.get("symptomatic"),
                )

            return DiseaseStateChanged(
                body_id=EntityId(_str_field(fields, "body_id", path=path)),
                before=_decode_row(fields["before"], row_path=f"{path}.before"),
                after=_decode_row(fields["after"], row_path=f"{path}.after"),
            )

        if kind == "ecological_resource_changed":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V25,
                EVENT_SCHEMA_REPLAY_V26,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            if set(fields) != {
                "resource_id",
                "before_damage_tenths",
                "after_damage_tenths",
            }:
                raise DomainSerializationError("invalid_fields", path)
            before = fields["before_damage_tenths"]
            after = fields["after_damage_tenths"]
            if type(before) is not int or isinstance(before, bool):
                raise DomainSerializationError("invalid_int", path)
            if type(after) is not int or isinstance(after, bool):
                raise DomainSerializationError("invalid_int", path)
            return EcologicalResourceChanged(
                resource_id=EntityId(_str_field(fields, "resource_id", path=path)),
                before_damage_tenths=before,
                after_damage_tenths=after,
            )

        if kind == "resource_pressure_recorded":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V26,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            expected = {
                "resource_id",
                "start_tenths",
                "post_action_tenths",
                "healthy_potential_tenths",
                "effective_potential_tenths",
                "damage_threshold_tenths",
                "before_damage_tenths",
                "after_damage_tenths",
                "regenerated_tenths",
            }
            if set(fields) != expected:
                raise DomainSerializationError("invalid_fields", path)

            def _tenths(name: str) -> int:
                value = fields[name]
                if type(value) is not int or isinstance(value, bool):
                    raise DomainSerializationError("invalid_int", path)
                if value < 0 or value > 10000:
                    raise DomainSerializationError("invalid_int", path)
                return value

            return ResourcePressureRecorded(
                resource_id=EntityId(_str_field(fields, "resource_id", path=path)),
                start_tenths=_tenths("start_tenths"),
                post_action_tenths=_tenths("post_action_tenths"),
                healthy_potential_tenths=_tenths("healthy_potential_tenths"),
                effective_potential_tenths=_tenths("effective_potential_tenths"),
                damage_threshold_tenths=_tenths("damage_threshold_tenths"),
                before_damage_tenths=_tenths("before_damage_tenths"),
                after_damage_tenths=_tenths("after_damage_tenths"),
                regenerated_tenths=_tenths("regenerated_tenths"),
            )

        if kind == "disaster_resolved":
            if schema_version != EVENT_SCHEMA_REPLAY_V26:
                raise DomainSerializationError("invalid_event_schema_version", path)
            if set(fields) != {
                "rule_id",
                "disaster_kind",
                "origin",
                "target",
                "outcome",
                "effect",
            }:
                raise DomainSerializationError("invalid_fields", path)
            from world.disasters import DisasterKind, DisasterOrigin
            from world.infrastructure import InfrastructureKind

            raw_target = fields["target"]
            if not isinstance(raw_target, dict):
                raise DomainSerializationError("invalid_object", f"{path}.target")
            target_type = raw_target.get("type")
            if target_type == "resource":
                if set(raw_target) != {"type", "resource_id"}:
                    raise DomainSerializationError("invalid_fields", f"{path}.target")
                decoded_target: object = DisasterResourceTargetView(
                    resource_id=EntityId(
                        _str_field(raw_target, "resource_id", path=f"{path}.target")
                    )
                )
            elif target_type == "infrastructure":
                if set(raw_target) != {
                    "type",
                    "location_id",
                    "endpoint_location_id",
                    "infrastructure_kind",
                }:
                    raise DomainSerializationError("invalid_fields", f"{path}.target")
                endpoint = raw_target["endpoint_location_id"]
                decoded_target = DisasterInfrastructureTargetView(
                    location_id=EntityId(
                        _str_field(raw_target, "location_id", path=f"{path}.target")
                    ),
                    endpoint_location_id=(
                        None if endpoint is None else EntityId(str(endpoint))
                    ),
                    infrastructure_kind=InfrastructureKind(
                        _str_field(
                            raw_target, "infrastructure_kind", path=f"{path}.target"
                        )
                    ),
                )
            elif target_type == "location":
                if set(raw_target) != {"type", "location_id"}:
                    raise DomainSerializationError("invalid_fields", f"{path}.target")
                decoded_target = DisasterLocationTargetView(
                    location_id=EntityId(
                        _str_field(raw_target, "location_id", path=f"{path}.target")
                    )
                )
            else:
                raise DomainSerializationError("invalid_fields", f"{path}.target")
            raw_effect = fields["effect"]
            if raw_effect is None:
                decoded_effect: object | None = None
            elif isinstance(raw_effect, dict):
                effect_type = raw_effect.get("type")
                if effect_type == "stock":
                    if set(raw_effect) != {
                        "type",
                        "quantity_before_tenths",
                        "quantity_after_tenths",
                        "damage_before_tenths",
                        "damage_after_tenths",
                    }:
                        raise DomainSerializationError(
                            "invalid_fields", f"{path}.effect"
                        )
                    decoded_effect = DisasterStockEffectRecord(
                        quantity_before_tenths=int(raw_effect["quantity_before_tenths"]),
                        quantity_after_tenths=int(raw_effect["quantity_after_tenths"]),
                        damage_before_tenths=int(raw_effect["damage_before_tenths"]),
                        damage_after_tenths=int(raw_effect["damage_after_tenths"]),
                    )
                elif effect_type == "infrastructure":
                    if set(raw_effect) != {"type", "asset_id"}:
                        raise DomainSerializationError(
                            "invalid_fields", f"{path}.effect"
                        )
                    decoded_effect = DisasterInfrastructureEffectRecord(
                        asset_id=EntityId(
                            _str_field(raw_effect, "asset_id", path=f"{path}.effect")
                        )
                    )
                elif effect_type == "surge":
                    if set(raw_effect) != {"type", "additional_latent_count"}:
                        raise DomainSerializationError(
                            "invalid_fields", f"{path}.effect"
                        )
                    decoded_effect = DisasterSurgeEffectRecord(
                        additional_latent_count=int(
                            raw_effect["additional_latent_count"]
                        )
                    )
                else:
                    raise DomainSerializationError("invalid_fields", f"{path}.effect")
            else:
                raise DomainSerializationError("invalid_object", f"{path}.effect")
            return DisasterResolved(
                rule_id=_str_field(fields, "rule_id", path=path),
                disaster_kind=DisasterKind(
                    _str_field(fields, "disaster_kind", path=path)
                ),
                origin=DisasterOrigin(_str_field(fields, "origin", path=path)),
                target=decoded_target,  # type: ignore[arg-type]
                outcome=DisasterOutcome(_str_field(fields, "outcome", path=path)),
                effect=decoded_effect,  # type: ignore[arg-type]
            )

        if kind == "route_condition_changed":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V24,
                EVENT_SCHEMA_REPLAY_V25,
                EVENT_SCHEMA_REPLAY_V26,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            allowed = {
                "as_of_tick",
                "blockage_cause",
                "capacity",
                "current_seasonal_availability",
                "current_status",
                "destination_location_id",
                "duration_ticks",
                "fatigue_cost",
                "infrastructure_quality",
                "origin_location_id",
                "previous_seasonal_availability",
                "previous_status",
                "previous_blockage_cause",
                "previous_capacity",
                "previous_duration_ticks",
                "previous_fatigue_cost",
                "previous_infrastructure_quality",
                "previous_reason_codes",
                "previous_risk",
                "reason_codes",
                "risk",
                "season",
            }
            if set(fields) - allowed:
                raise DomainSerializationError("invalid_fields", path)
            raw_codes = fields.get("reason_codes")
            if not isinstance(raw_codes, list) or any(
                not isinstance(code, str) for code in raw_codes
            ):
                raise DomainSerializationError("invalid_fields", path)
            raw_season = fields.get("season")
            if raw_season is not None and not isinstance(raw_season, str):
                raise DomainSerializationError("invalid_fields", path)
            return RouteConditionChanged(
                origin_location_id=EntityId(
                    _str_field(fields, "origin_location_id", path=path)
                ),
                destination_location_id=EntityId(
                    _str_field(fields, "destination_location_id", path=path)
                ),
                previous_status=_str_field(fields, "previous_status", path=path),
                current_status=_str_field(fields, "current_status", path=path),
                previous_seasonal_availability=_str_field(
                    fields, "previous_seasonal_availability", path=path
                ),
                current_seasonal_availability=_str_field(
                    fields, "current_seasonal_availability", path=path
                ),
                duration_ticks=_int_field(fields, "duration_ticks", path=path),
                fatigue_cost=_float_field(fields, "fatigue_cost", path=path),
                capacity=_int_field(fields, "capacity", path=path),
                risk=_float_field(fields, "risk", path=path),
                infrastructure_quality=_float_field(
                    fields, "infrastructure_quality", path=path
                ),
                blockage_cause=_str_field(fields, "blockage_cause", path=path),
                reason_codes=tuple(raw_codes),
                season=raw_season,
                as_of_tick=_int_field(fields, "as_of_tick", path=path),
                previous_duration_ticks=(
                    _int_field(fields, "previous_duration_ticks", path=path)
                    if "previous_duration_ticks" in fields
                    else None
                ),
                previous_fatigue_cost=(
                    _float_field(fields, "previous_fatigue_cost", path=path)
                    if "previous_fatigue_cost" in fields
                    else None
                ),
                previous_capacity=(
                    _int_field(fields, "previous_capacity", path=path)
                    if "previous_capacity" in fields
                    else None
                ),
                previous_risk=(
                    _float_field(fields, "previous_risk", path=path)
                    if "previous_risk" in fields
                    else None
                ),
                previous_infrastructure_quality=(
                    _float_field(fields, "previous_infrastructure_quality", path=path)
                    if "previous_infrastructure_quality" in fields
                    else None
                ),
                previous_blockage_cause=(
                    _str_field(fields, "previous_blockage_cause", path=path)
                    if "previous_blockage_cause" in fields
                    else None
                ),
                previous_reason_codes=(
                    tuple(fields["previous_reason_codes"])
                    if "previous_reason_codes" in fields
                    and isinstance(fields["previous_reason_codes"], list)
                    and all(
                        isinstance(code, str)
                        for code in fields["previous_reason_codes"]
                    )
                    else None
                ),
            )
        if kind in {
            "infrastructure_constructed",
            "infrastructure_repaired",
            "infrastructure_damaged",
            "infrastructure_decayed",
            "infrastructure_destroyed",
        }:
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            allowed = {
                "asset_id",
                "asset_kind",
                "endpoint_location_id",
                "integrity",
                "linked_project_id",
                "linked_structure_id",
                "location_id",
                "status",
                "tick",
                "topology",
            }
            if set(fields) - allowed:
                raise DomainSerializationError("invalid_fields", path)
            endpoint_raw = fields.get("endpoint_location_id")
            linked_raw = fields.get("linked_structure_id")
            payload = {
                "asset_id": EntityId(_str_field(fields, "asset_id", path=path)),
                "asset_kind": _str_field(fields, "asset_kind", path=path),
                "topology": _str_field(fields, "topology", path=path),
                "status": _str_field(fields, "status", path=path),
                "integrity": _float_field(fields, "integrity", path=path),
                "location_id": EntityId(_str_field(fields, "location_id", path=path)),
                "endpoint_location_id": (
                    None if endpoint_raw is None else EntityId(str(endpoint_raw))
                ),
                "linked_structure_id": (
                    None if linked_raw is None else EntityId(str(linked_raw))
                ),
                "linked_project_id": EntityId(
                    _str_field(fields, "linked_project_id", path=path)
                ),
                "tick": _int_field(fields, "tick", path=path),
            }
            cls = {
                "infrastructure_constructed": InfrastructureConstructed,
                "infrastructure_repaired": InfrastructureRepaired,
                "infrastructure_damaged": InfrastructureDamaged,
                "infrastructure_decayed": InfrastructureDecayed,
                "infrastructure_destroyed": InfrastructureDestroyed,
            }[kind]
            return cast(Any, cls)(**payload)
        if kind == "contact_recorded":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V22,
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            allowed = {
                "destination_region_id",
                "journey_id",
                "location_id",
                "origin_region_id",
                "participant_ids",
                "present_ids",
                "relocation_kind",
            }
            if set(fields) - allowed:
                raise DomainSerializationError("invalid_fields", path)
            relocation_kind = _str_field(fields, "relocation_kind", path=path)
            if relocation_kind not in {"journey_arrived", "fled", "move"}:
                raise DomainSerializationError("invalid_string", path)
            journey_id = (
                _str_field(fields, "journey_id", path=path)
                if "journey_id" in fields
                else None
            )
            participants = fields["participant_ids"]
            present = fields["present_ids"]
            if not isinstance(participants, list) or not isinstance(present, list):
                raise DomainSerializationError("invalid_array", path)
            return ContactRecorded(
                relocation_kind=cast(
                    "Literal['journey_arrived', 'fled', 'move']", relocation_kind
                ),
                journey_id=journey_id,
                location_id=EntityId(_str_field(fields, "location_id", path=path)),
                participant_ids=tuple(
                    EntityId(
                        _require_str_item(item, path=f"{path}.participant_ids[{index}]")
                    )
                    for index, item in enumerate(participants)
                ),
                present_ids=tuple(
                    EntityId(
                        _require_str_item(item, path=f"{path}.present_ids[{index}]")
                    )
                    for index, item in enumerate(present)
                ),
                origin_region_id=_str_field(fields, "origin_region_id", path=path),
                destination_region_id=_str_field(
                    fields, "destination_region_id", path=path
                ),
            )
        if kind == "move":
            allowed = {
                "destination_id",
                "resulting_location_id",
                "fatigue_delta",
                "resulting_fatigue",
            }
            if set(fields) - allowed or "destination_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            resulting = (
                EntityId(_str_field(fields, "resulting_location_id", path=path))
                if "resulting_location_id" in fields
                else None
            )
            return Moved(
                EntityId(_str_field(fields, "destination_id", path=path)),
                resulting_location_id=resulting,
                fatigue_delta=(
                    _float_field(fields, "fatigue_delta", path=path)
                    if "fatigue_delta" in fields
                    else None
                ),
                resulting_fatigue=(
                    _float_field(fields, "resulting_fatigue", path=path)
                    if "resulting_fatigue" in fields
                    else None
                ),
            )
        if kind == "journey_started":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V21,
                EVENT_SCHEMA_REPLAY_V22,
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            _require_keys(
                fields,
                {
                    "command_kind",
                    "fatigue_delta",
                    "journey",
                    "resulting_actor_fatigue",
                },
                path=path,
            )
            raw_journey = fields["journey"]
            if not isinstance(raw_journey, dict):
                raise DomainSerializationError("invalid_object", f"{path}.journey")
            journey_path = f"{path}.journey"
            _require_keys(
                raw_journey,
                {
                    "actor_body_id",
                    "arrival_wait_deadline_tick",
                    "charged_fatigue_cost",
                    "destination_location_id",
                    "destination_region_id",
                    "due_tick",
                    "journey_id",
                    "origin_location_id",
                    "origin_region_id",
                    "participant_body_ids",
                    "start_tick",
                },
                path=journey_path,
            )
            participant_ids = raw_journey["participant_body_ids"]
            if not isinstance(participant_ids, list):
                raise DomainSerializationError(
                    "invalid_array", f"{journey_path}.participant_body_ids"
                )
            origin_region = _optional_str(
                raw_journey, "origin_region_id", path=journey_path
            )
            destination_region = _optional_str(
                raw_journey, "destination_region_id", path=journey_path
            )
            journey = Journey(
                journey_id=_str_field(raw_journey, "journey_id", path=journey_path),
                participant_body_ids=tuple(
                    EntityId(
                        _require_str_item(
                            item,
                            path=f"{journey_path}.participant_body_ids[{index}]",
                        )
                    )
                    for index, item in enumerate(participant_ids)
                ),
                actor_body_id=EntityId(
                    _str_field(raw_journey, "actor_body_id", path=journey_path)
                ),
                origin_location_id=EntityId(
                    _str_field(raw_journey, "origin_location_id", path=journey_path)
                ),
                destination_location_id=EntityId(
                    _str_field(
                        raw_journey, "destination_location_id", path=journey_path
                    )
                ),
                origin_region_id=origin_region,
                destination_region_id=destination_region,
                start_tick=_int_field(raw_journey, "start_tick", path=journey_path),
                due_tick=_int_field(raw_journey, "due_tick", path=journey_path),
                charged_fatigue_cost=_float_field(
                    raw_journey, "charged_fatigue_cost", path=journey_path
                ),
                arrival_wait_deadline_tick=_int_field(
                    raw_journey,
                    "arrival_wait_deadline_tick",
                    path=journey_path,
                ),
            )
            command_kind = _str_field(fields, "command_kind", path=path)
            if command_kind not in {"move", "transport"}:
                raise DomainSerializationError("invalid_string", f"{path}.command_kind")
            return JourneyStarted(
                journey=journey,
                command_kind=cast(Literal["move", "transport"], command_kind),
                fatigue_delta=_float_field(fields, "fatigue_delta", path=path),
                resulting_actor_fatigue=_float_field(
                    fields, "resulting_actor_fatigue", path=path
                ),
            )
        if kind in {"journey_arrived", "journey_ended"}:
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V21,
                EVENT_SCHEMA_REPLAY_V22,
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            allowed = {
                "destination_location_id",
                "journey_id",
                "origin_location_id",
                "participant_body_ids",
            }
            if kind == "journey_ended":
                allowed.add("reason")
            _require_keys(fields, allowed, path=path)
            participant_ids = fields["participant_body_ids"]
            if not isinstance(participant_ids, list):
                raise DomainSerializationError(
                    "invalid_array", f"{path}.participant_body_ids"
                )
            journey_id = _str_field(fields, "journey_id", path=path)
            participants = tuple(
                EntityId(
                    _require_str_item(
                        item, path=f"{path}.participant_body_ids[{index}]"
                    )
                )
                for index, item in enumerate(participant_ids)
            )
            origin_location_id = EntityId(
                _str_field(fields, "origin_location_id", path=path)
            )
            destination_location_id = EntityId(
                _str_field(fields, "destination_location_id", path=path)
            )
            if kind == "journey_arrived":
                return JourneyArrived(
                    journey_id,
                    participants,
                    origin_location_id,
                    destination_location_id,
                )
            reason = _str_field(fields, "reason", path=path)
            if reason not in {"participant_dead", "arrival_timeout"}:
                raise DomainSerializationError("invalid_string", f"{path}.reason")
            return JourneyEnded(
                journey_id,
                participants,
                origin_location_id,
                destination_location_id,
                reason=cast(Literal["participant_dead", "arrival_timeout"], reason),
            )
        if kind == "search":
            allowed = {
                "target_id",
                "success",
                "created_item_id",
                "extracted_quantity",
                "resulting_resource_quantity",
            }
            if set(fields) - allowed or "target_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            target = _optional_str(fields, "target_id", path=path)
            created = (
                EntityId(_str_field(fields, "created_item_id", path=path))
                if "created_item_id" in fields
                else None
            )
            success = fields.get("success")
            if success is not None and type(success) is not bool:
                raise DomainSerializationError("invalid_bool", f"{path}.success")
            return Searched(
                None if target is None else EntityId(target),
                success=success,
                created_item_id=created,
                extracted_quantity=(
                    _float_field(fields, "extracted_quantity", path=path)
                    if "extracted_quantity" in fields
                    else None
                ),
                resulting_resource_quantity=(
                    _float_field(fields, "resulting_resource_quantity", path=path)
                    if "resulting_resource_quantity" in fields
                    else None
                ),
            )
        if kind == "take":
            allowed = {"item_id", "resulting_holder_id"}
            if set(fields) - allowed or "item_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            holder = (
                EntityId(_str_field(fields, "resulting_holder_id", path=path))
                if "resulting_holder_id" in fields
                else None
            )
            return Taken(
                EntityId(_str_field(fields, "item_id", path=path)),
                resulting_holder_id=holder,
            )
        if kind == "drop":
            allowed = {"item_id", "resulting_location_id"}
            if set(fields) - allowed or "item_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            location = (
                EntityId(_str_field(fields, "resulting_location_id", path=path))
                if "resulting_location_id" in fields
                else None
            )
            return Dropped(
                EntityId(_str_field(fields, "item_id", path=path)),
                resulting_location_id=location,
            )
        if kind == "give":
            allowed = {"recipient_id", "item_id", "resulting_holder_id"}
            missing = "recipient_id" not in fields or "item_id" not in fields
            if set(fields) - allowed or missing:
                raise DomainSerializationError("invalid_fields", path)
            holder = (
                EntityId(_str_field(fields, "resulting_holder_id", path=path))
                if "resulting_holder_id" in fields
                else None
            )
            return Given(
                EntityId(_str_field(fields, "recipient_id", path=path)),
                EntityId(_str_field(fields, "item_id", path=path)),
                resulting_holder_id=holder,
            )
        if kind == "eat":
            allowed = {"item_id", "hunger_delta", "resulting_hunger"}
            if set(fields) - allowed or "item_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            return Eaten(
                EntityId(_str_field(fields, "item_id", path=path)),
                hunger_delta=(
                    _float_field(fields, "hunger_delta", path=path)
                    if "hunger_delta" in fields
                    else None
                ),
                resulting_hunger=(
                    _float_field(fields, "resulting_hunger", path=path)
                    if "resulting_hunger" in fields
                    else None
                ),
            )
        if kind == "drink":
            allowed = {
                "source_id",
                "consumed_item",
                "quantity_delta",
                "resulting_resource_quantity",
                "thirst_delta",
                "resulting_thirst",
            }
            if set(fields) - allowed or "source_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            consumed = fields.get("consumed_item")
            if consumed is not None and type(consumed) is not bool:
                raise DomainSerializationError("invalid_bool", f"{path}.consumed_item")
            return Drunk(
                EntityId(_str_field(fields, "source_id", path=path)),
                consumed_item=consumed,
                quantity_delta=(
                    _float_field(fields, "quantity_delta", path=path)
                    if "quantity_delta" in fields
                    else None
                ),
                resulting_resource_quantity=(
                    _float_field(fields, "resulting_resource_quantity", path=path)
                    if "resulting_resource_quantity" in fields
                    else None
                ),
                thirst_delta=(
                    _float_field(fields, "thirst_delta", path=path)
                    if "thirst_delta" in fields
                    else None
                ),
                resulting_thirst=(
                    _float_field(fields, "resulting_thirst", path=path)
                    if "resulting_thirst" in fields
                    else None
                ),
            )
        if kind == "sleep":
            allowed = {"fatigue_delta", "resulting_fatigue"}
            if set(fields) - allowed:
                raise DomainSerializationError("invalid_fields", path)
            return Slept(
                fatigue_delta=(
                    _float_field(fields, "fatigue_delta", path=path)
                    if "fatigue_delta" in fields
                    else None
                ),
                resulting_fatigue=(
                    _float_field(fields, "resulting_fatigue", path=path)
                    if "resulting_fatigue" in fields
                    else None
                ),
            )
        if kind == "talk":
            if "recipient_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            return Talked(
                EntityId(_str_field(fields, "recipient_id", path=path)),
                _decode_event_communication_utterance(
                    fields,
                    path=path,
                    schema_version=schema_version,
                    speaker_id=speaker_id,
                    event_id=event_id,
                ),
            )
        if kind == "ask":
            if "recipient_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            return Asked(
                EntityId(_str_field(fields, "recipient_id", path=path)),
                _decode_event_communication_utterance(
                    fields,
                    path=path,
                    schema_version=schema_version,
                    speaker_id=speaker_id,
                    event_id=event_id,
                ),
            )
        if kind == "tell":
            if "recipient_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            return Told(
                EntityId(_str_field(fields, "recipient_id", path=path)),
                _decode_event_communication_utterance(
                    fields,
                    path=path,
                    schema_version=schema_version,
                    speaker_id=speaker_id,
                    event_id=event_id,
                ),
            )
        if kind == "help":
            allowed = {
                "target_id",
                "health_delta",
                "resulting_target_health",
                "helper_fatigue_delta",
                "resulting_helper_fatigue",
            }
            if set(fields) - allowed or "target_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            return Helped(
                EntityId(_str_field(fields, "target_id", path=path)),
                health_delta=(
                    _float_field(fields, "health_delta", path=path)
                    if "health_delta" in fields
                    else None
                ),
                resulting_target_health=(
                    _float_field(fields, "resulting_target_health", path=path)
                    if "resulting_target_health" in fields
                    else None
                ),
                helper_fatigue_delta=(
                    _float_field(fields, "helper_fatigue_delta", path=path)
                    if "helper_fatigue_delta" in fields
                    else None
                ),
                resulting_helper_fatigue=(
                    _float_field(fields, "resulting_helper_fatigue", path=path)
                    if "resulting_helper_fatigue" in fields
                    else None
                ),
            )
        if kind == "feed":
            allowed = {
                "target_id",
                "item_id",
                "item_kind",
                "hunger_delta",
                "thirst_delta",
                "resulting_target_hunger",
                "resulting_target_thirst",
            }
            if set(fields) - allowed or not {
                "target_id",
                "item_id",
                "item_kind",
            } <= set(fields):
                raise DomainSerializationError("invalid_fields", path)
            return Fed(
                EntityId(_str_field(fields, "target_id", path=path)),
                EntityId(_str_field(fields, "item_id", path=path)),
                _str_field(fields, "item_kind", path=path),
                hunger_delta=(
                    _float_field(fields, "hunger_delta", path=path)
                    if "hunger_delta" in fields
                    else None
                ),
                thirst_delta=(
                    _float_field(fields, "thirst_delta", path=path)
                    if "thirst_delta" in fields
                    else None
                ),
                resulting_target_hunger=(
                    _float_field(fields, "resulting_target_hunger", path=path)
                    if "resulting_target_hunger" in fields
                    else None
                ),
                resulting_target_thirst=(
                    _float_field(fields, "resulting_target_thirst", path=path)
                    if "resulting_target_thirst" in fields
                    else None
                ),
            )
        if kind == "transport":
            allowed = {
                "target_id",
                "destination_id",
                "origin_location_id",
                "helper_fatigue_delta",
                "resulting_helper_fatigue",
            }
            if set(fields) - allowed or not {"target_id", "destination_id"} <= set(
                fields
            ):
                raise DomainSerializationError("invalid_fields", path)
            origin_raw = fields.get("origin_location_id")
            return Transported(
                EntityId(_str_field(fields, "target_id", path=path)),
                EntityId(_str_field(fields, "destination_id", path=path)),
                origin_location_id=(
                    None
                    if origin_raw is None
                    else EntityId(_str_field(fields, "origin_location_id", path=path))
                ),
                helper_fatigue_delta=(
                    _float_field(fields, "helper_fatigue_delta", path=path)
                    if "helper_fatigue_delta" in fields
                    else None
                ),
                resulting_helper_fatigue=(
                    _float_field(fields, "resulting_helper_fatigue", path=path)
                    if "resulting_helper_fatigue" in fields
                    else None
                ),
            )
        if kind == "attack":
            allowed = {"target_id", "hit", "damage", "resulting_target_health"}
            if set(fields) - allowed or "target_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            hit = fields.get("hit")
            if hit is not None and type(hit) is not bool:
                raise DomainSerializationError("invalid_bool", f"{path}.hit")
            damage = (
                _int_field(fields, "damage", path=path) if "damage" in fields else None
            )
            return Attacked(
                EntityId(_str_field(fields, "target_id", path=path)),
                hit=hit,
                damage=damage,
                resulting_target_health=(
                    _float_field(fields, "resulting_target_health", path=path)
                    if "resulting_target_health" in fields
                    else None
                ),
            )
        if kind == "flee":
            allowed = {
                "threat_id",
                "success",
                "destination_id",
                "fatigue_delta",
                "resulting_fatigue",
            }
            if set(fields) - allowed or "threat_id" not in fields:
                raise DomainSerializationError("invalid_fields", path)
            threat = _optional_str(fields, "threat_id", path=path)
            success = fields.get("success")
            if success is not None and type(success) is not bool:
                raise DomainSerializationError("invalid_bool", f"{path}.success")
            destination = (
                EntityId(_str_field(fields, "destination_id", path=path))
                if "destination_id" in fields
                else None
            )
            return Fled(
                None if threat is None else EntityId(threat),
                success=success,
                destination_id=destination,
                fatigue_delta=(
                    _float_field(fields, "fatigue_delta", path=path)
                    if "fatigue_delta" in fields
                    else None
                ),
                resulting_fatigue=(
                    _float_field(fields, "resulting_fatigue", path=path)
                    if "resulting_fatigue" in fields
                    else None
                ),
            )
        if kind == "wait":
            _require_keys(fields, set(), path=path)
            return Waited()
        if kind == "weather_changed":
            _require_keys(fields, {"location_id", "condition"}, path=path)
            return WeatherChanged(
                EntityId(_str_field(fields, "location_id", path=path)),
                WeatherCondition(_str_field(fields, "condition", path=path)),
            )
        if kind == "resource_regenerated":
            _require_keys(
                fields,
                {"resource_id", "quantity_delta", "resulting_quantity"},
                path=path,
            )
            return ResourceRegenerated(
                EntityId(_str_field(fields, "resource_id", path=path)),
                _float_field(fields, "quantity_delta", path=path),
                _float_field(fields, "resulting_quantity", path=path),
            )
        if kind == "needs_applied":
            _require_keys(
                fields,
                {
                    "body_id",
                    "resulting_hunger",
                    "resulting_thirst",
                    "resulting_fatigue",
                    "health_delta",
                    "resulting_health",
                },
                path=path,
            )
            return NeedsApplied(
                EntityId(_str_field(fields, "body_id", path=path)),
                _float_field(fields, "resulting_hunger", path=path),
                _float_field(fields, "resulting_thirst", path=path),
                _float_field(fields, "resulting_fatigue", path=path),
                _float_field(fields, "health_delta", path=path),
                _float_field(fields, "resulting_health", path=path),
            )
        if kind == "exposure_applied":
            _require_keys(
                fields,
                {
                    "body_id",
                    "ambient_celsius",
                    "resulting_temperature",
                    "health_delta",
                    "resulting_health",
                },
                path=path,
            )
            return ExposureApplied(
                EntityId(_str_field(fields, "body_id", path=path)),
                _float_field(fields, "ambient_celsius", path=path),
                _float_field(fields, "resulting_temperature", path=path),
                _float_field(fields, "health_delta", path=path),
                _float_field(fields, "resulting_health", path=path),
            )
        if kind == "died":
            _require_keys(
                fields,
                {"body_id", "death_cause", "resulting_life_status"},
                path=path,
            )
            return Died(
                EntityId(_str_field(fields, "body_id", path=path)),
                DeathCause(_str_field(fields, "death_cause", path=path)),
                LifeStatus(_str_field(fields, "resulting_life_status", path=path)),
            )
        if kind in {
            "resource_harvested",
            "craft_started",
            "item_crafted",
            "structure_built",
            "structure_repaired",
            "item_stored",
        }:
            if schema_version not in {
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
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_production_details(kind, fields, path=path)
        if kind in {
            "season_changed",
            "temperature_band_changed",
            "resource_node_depleted",
            "resource_node_recovered",
            "environmental_hazard_started",
            "environmental_hazard_ended",
        }:
            if schema_version not in {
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
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_environment_details(kind, fields, path=path)
        if kind in {
            "artifact_created",
            "artifact_modified",
            "artifact_moved",
            "artifact_destroyed",
            "artifact_copied",
            "artifact_annotated",
            "artifact_damaged",
            "artifact_partially_lost",
        }:
            if schema_version not in {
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
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            if kind in {
                "artifact_copied",
                "artifact_annotated",
                "artifact_damaged",
                "artifact_partially_lost",
            } and schema_version not in {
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
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_artifact_details(kind, fields, path=path)
        if kind in {
            "agent_created",
            "agent_entered_world",
            "lifecycle_stage_changed",
        }:
            if schema_version not in {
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
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_lifecycle_details(kind, fields, path=path)
        if kind == "agent_initialization_recorded":
            if schema_version not in {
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
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_lifecycle_details(kind, fields, path=path)

        if kind in {
            "corpse_custody_opened",
            "taken_from_corpse",
            "possession_claim_asserted",
        }:
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V16,
                EVENT_SCHEMA_REPLAY_V17,
                EVENT_SCHEMA_REPLAY_V18,
                EVENT_SCHEMA_REPLAY_V19,
                EVENT_SCHEMA_REPLAY_V20,
                EVENT_SCHEMA_REPLAY_V21,
                EVENT_SCHEMA_REPLAY_V22,
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_possession_details(kind, fields, path=path)
        if kind == "commitment_declared":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V17,
                EVENT_SCHEMA_REPLAY_V18,
                EVENT_SCHEMA_REPLAY_V19,
                EVENT_SCHEMA_REPLAY_V20,
                EVENT_SCHEMA_REPLAY_V21,
                EVENT_SCHEMA_REPLAY_V22,
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                _LOG.error(
                    "event_kind_schema_mismatch kind=%s reason_code=%s",
                    kind,
                    "invalid_event_schema_version",
                )
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_commitment_declared(fields, path=path)
        if kind in {
            "exchange_proposed",
            "exchange_withdrawn",
            "exchange_completed",
        }:
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V18,
                EVENT_SCHEMA_REPLAY_V19,
                EVENT_SCHEMA_REPLAY_V20,
                EVENT_SCHEMA_REPLAY_V21,
                EVENT_SCHEMA_REPLAY_V22,
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                _LOG.error(
                    "event_kind_schema_mismatch kind=%s reason_code=%s",
                    kind,
                    "invalid_event_schema_version",
                )
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_exchange_details(kind, fields, path=path)
        if kind == "experiment_resolved":
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V15,
                EVENT_SCHEMA_REPLAY_V16,
                EVENT_SCHEMA_REPLAY_V17,
                EVENT_SCHEMA_REPLAY_V18,
                EVENT_SCHEMA_REPLAY_V19,
                EVENT_SCHEMA_REPLAY_V20,
                EVENT_SCHEMA_REPLAY_V21,
                EVENT_SCHEMA_REPLAY_V22,
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_experiment_resolved(fields, path=path)
        if kind in {
            "repository_established",
            "repository_member_deposited",
            "repository_member_retrieved",
            "repository_maintained",
            "repository_indexed",
            "repository_neglected",
        }:
            if schema_version not in {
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
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_repository_details(kind, fields, path=path)
        if kind == "kinship_edge_recorded":
            if schema_version != EVENT_SCHEMA_REPLAY_V11:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_lifecycle_details(kind, fields, path=path)
        if kind in {
            "project_created",
            "project_contributed",
            "project_shortage",
            "project_abandoned",
            "project_completed",
        }:
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V19,
                EVENT_SCHEMA_REPLAY_V20,
                EVENT_SCHEMA_REPLAY_V21,
                EVENT_SCHEMA_REPLAY_V22,
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_project_or_public_details(
                kind, fields, path=path, schema_version=schema_version
            )
        if kind in {
            "public_good_benefit",
            "public_good_maintained",
            "public_good_opposed",
        }:
            if schema_version not in {
                EVENT_SCHEMA_REPLAY_V20,
                EVENT_SCHEMA_REPLAY_V21,
                EVENT_SCHEMA_REPLAY_V22,
                EVENT_SCHEMA_REPLAY_V23,
                EVENT_SCHEMA_REPLAY_V27,
                EVENT_SCHEMA_REPLAY_V28,
                EVENT_SCHEMA_REPLAY_V29,
            }:
                _LOG.warning(
                    "public_good event rejected on pre-v20 payload kind=%s",
                    kind,
                )
                raise DomainSerializationError("invalid_event_schema_version", path)
            return _decode_project_or_public_details(
                kind, fields, path=path, schema_version=schema_version
            )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc
    raise DomainSerializationError("unknown_type", f"{path}.kind")


def _decode_repository_details(
    kind: str, fields: dict[str, Any], *, path: str
) -> object:
    success = fields.get("success")
    if type(success) is not bool:
        raise DomainSerializationError("invalid_bool", f"{path}.success")
    if kind == "repository_established":
        _require_keys(
            fields,
            {
                "repository_id",
                "location_id",
                "structure_id",
                "founder_ids",
                "access_mode",
                "established_tick",
                "success",
            },
            path=path,
        )
        structure_raw = fields["structure_id"]
        structure_id = None if structure_raw is None else EntityId(str(structure_raw))
        founders_raw = fields["founder_ids"]
        if not isinstance(founders_raw, list):
            raise DomainSerializationError("invalid_fields", path)
        founder_ids = tuple(EntityId(str(item)) for item in founders_raw)
        return RepositoryEstablished(
            EntityId(_str_field(fields, "repository_id", path=path)),
            EntityId(_str_field(fields, "location_id", path=path)),
            structure_id,
            founder_ids,
            _str_field(fields, "access_mode", path=path),
            _int_field(fields, "established_tick", path=path),
            success,
        )
    if kind == "repository_member_deposited":
        _require_keys(
            fields,
            {
                "repository_id",
                "artifact_id",
                "member_count",
                "actor_id",
                "success",
            },
            path=path,
        )
        return RepositoryMemberDeposited(
            EntityId(_str_field(fields, "repository_id", path=path)),
            EntityId(_str_field(fields, "artifact_id", path=path)),
            _int_field(fields, "member_count", path=path),
            EntityId(_str_field(fields, "actor_id", path=path)),
            success,
        )
    if kind == "repository_member_retrieved":
        _require_keys(
            fields,
            {
                "repository_id",
                "artifact_id",
                "member_count",
                "actor_id",
                "hold",
                "success",
            },
            path=path,
        )
        hold = fields["hold"]
        if type(hold) is not bool:
            raise DomainSerializationError("invalid_bool", f"{path}.hold")
        return RepositoryMemberRetrieved(
            EntityId(_str_field(fields, "repository_id", path=path)),
            EntityId(_str_field(fields, "artifact_id", path=path)),
            _int_field(fields, "member_count", path=path),
            EntityId(_str_field(fields, "actor_id", path=path)),
            hold,
            success,
        )
    if kind == "repository_maintained":
        _require_keys(
            fields,
            {
                "repository_id",
                "mode",
                "prior_status",
                "next_status",
                "last_maintained_tick",
                "success",
            },
            path=path,
        )
        return RepositoryMaintained(
            EntityId(_str_field(fields, "repository_id", path=path)),
            _str_field(fields, "mode", path=path),
            _str_field(fields, "prior_status", path=path),
            _str_field(fields, "next_status", path=path),
            _int_field(fields, "last_maintained_tick", path=path),
            success,
        )
    if kind == "repository_indexed":
        _require_keys(
            fields,
            {
                "repository_id",
                "index_entry_count",
                "revision_bump",
                "success",
            },
            path=path,
        )
        return RepositoryIndexed(
            EntityId(_str_field(fields, "repository_id", path=path)),
            _int_field(fields, "index_entry_count", path=path),
            _int_field(fields, "revision_bump", path=path),
            success,
        )
    if kind == "repository_neglected":
        _require_keys(
            fields,
            {
                "repository_id",
                "neglect_streak",
                "prior_status",
                "next_status",
                "index_entries_dropped",
                "success",
            },
            path=path,
        )
        return RepositoryNeglected(
            EntityId(_str_field(fields, "repository_id", path=path)),
            _int_field(fields, "neglect_streak", path=path),
            _str_field(fields, "prior_status", path=path),
            _str_field(fields, "next_status", path=path),
            _int_field(fields, "index_entries_dropped", path=path),
            success,
        )
    raise DomainSerializationError("unknown_type", f"{path}.kind")


def _decode_id_tuple(
    fields: dict[str, Any], name: str, *, path: str
) -> tuple[EntityId, ...]:
    raw = fields[name]
    if not isinstance(raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.{name}")
    return tuple(EntityId(str(item)) for item in raw)


def _decode_kind_tuple(
    fields: dict[str, Any], name: str, *, path: str
) -> tuple[str, ...]:
    raw = fields[name]
    if not isinstance(raw, list) or any(type(item) is not str for item in raw):
        raise DomainSerializationError("invalid_array", f"{path}.{name}")
    return tuple(raw)


def _decode_exchange_details(kind: str, fields: dict[str, Any], *, path: str) -> object:
    """Decode replay-v18 exchange details. No reservation field."""
    if "reservation" in fields or "price" in fields:
        _LOG.error(
            "event_kind_schema_mismatch kind=%s reason_code=%s",
            kind,
            "invalid_fields",
        )
        raise DomainSerializationError("invalid_fields", path)
    base = {
        "act",
        "actor_id",
        "counterparty_id",
        "give_item_ids",
        "take_item_ids",
    }
    if kind == "exchange_completed":
        _require_keys(
            fields,
            base | {"give_item_kinds", "take_item_kinds"},
            path=path,
        )
        return ExchangeCompleted(
            EntityId(_str_field(fields, "actor_id", path=path)),
            EntityId(_str_field(fields, "counterparty_id", path=path)),
            _str_field(fields, "act", path=path),
            _decode_id_tuple(fields, "give_item_ids", path=path),
            _decode_id_tuple(fields, "take_item_ids", path=path),
            _decode_kind_tuple(fields, "give_item_kinds", path=path),
            _decode_kind_tuple(fields, "take_item_kinds", path=path),
        )
    _require_keys(fields, base, path=path)
    actor_id = EntityId(_str_field(fields, "actor_id", path=path))
    counterparty_id = EntityId(_str_field(fields, "counterparty_id", path=path))
    act = _str_field(fields, "act", path=path)
    give_ids = _decode_id_tuple(fields, "give_item_ids", path=path)
    take_ids = _decode_id_tuple(fields, "take_item_ids", path=path)
    if kind == "exchange_proposed":
        return ExchangeProposed(actor_id, counterparty_id, act, give_ids, take_ids)
    if kind == "exchange_withdrawn":
        return ExchangeWithdrawn(actor_id, counterparty_id, act, give_ids, take_ids)
    raise DomainSerializationError("unknown_type", f"{path}.kind")


def _decode_commitment_declared(
    fields: dict[str, Any], *, path: str
) -> CommitmentDeclared:
    required = {
        "act",
        "actor_id",
        "commitment_kind",
        "counterparty_id",
        "due_kind",
        "kind",
        "owed_by",
        "quantity",
        "service",
    }
    optional = {"due_tick", "item_kind", "now_item_kind"}
    unknown = set(fields) - required - optional
    if unknown:
        raise DomainSerializationError("unexpected_field", path)
    _require_keys(fields, required, path=path)
    due_tick = fields.get("due_tick")
    if due_tick is not None and type(due_tick) is not int:
        raise DomainSerializationError("invalid_model", path)
    item_kind = fields.get("item_kind")
    now_item_kind = fields.get("now_item_kind")
    return CommitmentDeclared(
        EntityId(_str_field(fields, "actor_id", path=path)),
        EntityId(_str_field(fields, "counterparty_id", path=path)),
        _str_field(fields, "commitment_kind", path=path),
        _str_field(fields, "act", path=path),
        _str_field(fields, "owed_by", path=path),
        _str_field(fields, "service", path=path),
        _int_field(fields, "quantity", path=path),
        _str_field(fields, "due_kind", path=path),
        None if item_kind is None else _str_field(fields, "item_kind", path=path),
        due_tick if isinstance(due_tick, int) else None,
        None
        if now_item_kind is None
        else _str_field(fields, "now_item_kind", path=path),
    )


def _decode_possession_details(
    kind: str, fields: dict[str, Any], *, path: str
) -> object:
    if kind == "corpse_custody_opened":
        _require_keys(
            fields,
            {"body_id", "location_id", "item_ids"},
            path=path,
        )
        raw_ids = fields["item_ids"]
        if not isinstance(raw_ids, list):
            raise DomainSerializationError("invalid_array", f"{path}.item_ids")
        item_ids: list[EntityId] = []
        for index, value in enumerate(raw_ids):
            if not isinstance(value, str):
                raise DomainSerializationError(
                    "invalid_string", f"{path}.item_ids[{index}]"
                )
            item_ids.append(EntityId(value))
        return CorpseCustodyOpened(
            EntityId(_str_field(fields, "body_id", path=path)),
            EntityId(_str_field(fields, "location_id", path=path)),
            tuple(item_ids),
        )
    if kind == "taken_from_corpse":
        _require_keys(
            fields,
            {"item_id", "source_body_id", "resulting_holder_id"},
            path=path,
        )
        return TakenFromCorpse(
            EntityId(_str_field(fields, "item_id", path=path)),
            EntityId(_str_field(fields, "source_body_id", path=path)),
            EntityId(_str_field(fields, "resulting_holder_id", path=path)),
        )
    if kind == "possession_claim_asserted":
        _require_keys(
            fields,
            {"decedent_id", "doctrine"},
            path=path,
            optional={"item_id"},
        )
        item_raw = fields.get("item_id")
        item_id = (
            None
            if item_raw is None
            else EntityId(_str_field(fields, "item_id", path=path))
        )
        return PossessionClaimAsserted(
            EntityId(_str_field(fields, "decedent_id", path=path)),
            _str_field(fields, "doctrine", path=path),
            item_id,
        )
    raise DomainSerializationError("unknown_type", f"{path}.kind")


def _decode_experiment_resolved(
    fields: dict[str, Any], *, path: str
) -> ExperimentResolved:
    _require_keys(
        fields,
        {
            "operator",
            "operand_a_id",
            "process_token",
            "outcome_class",
            "delta",
            "discovery_mode",
            "product_id",
            "health_delta",
        },
        path=path,
        optional={"operand_b_id", "resulting_health", "created_item_id"},
    )
    operand_b = (
        _optional_str(fields, "operand_b_id", path=path)
        if "operand_b_id" in fields
        else None
    )
    created = (
        _optional_str(fields, "created_item_id", path=path)
        if "created_item_id" in fields
        else None
    )
    resulting = (
        _float_field(fields, "resulting_health", path=path)
        if "resulting_health" in fields
        else None
    )
    return ExperimentResolved(
        operator=_str_field(fields, "operator", path=path),
        operand_a_id=EntityId(_str_field(fields, "operand_a_id", path=path)),
        operand_b_id=None if operand_b is None else EntityId(operand_b),
        process_token=_str_field(fields, "process_token", path=path),
        outcome_class=_str_field(fields, "outcome_class", path=path),
        delta=_str_field(fields, "delta", path=path),
        discovery_mode=_str_field(fields, "discovery_mode", path=path),
        product_id=_str_field(fields, "product_id", path=path),
        health_delta=_float_field(fields, "health_delta", path=path),
        resulting_health=resulting,
        created_item_id=None if created is None else EntityId(created),
    )


def _encode_world_event(value: WorldEvent, *, wire_schema: int = 1) -> dict[str, Any]:
    details_kind = value.details.kind
    if details_kind == "disease_state_changed":
        if value.schema_version not in {
            EVENT_SCHEMA_REPLAY_V24,
            EVENT_SCHEMA_REPLAY_V25,
            EVENT_SCHEMA_REPLAY_V26,
            EVENT_SCHEMA_REPLAY_V29,
        } or wire_schema != 2:
            raise DomainSerializationError(
                "invalid_event_schema_version", "$.schema_version"
            )
    if details_kind == "ecological_resource_changed":
        if value.schema_version not in {
            EVENT_SCHEMA_REPLAY_V25,
            EVENT_SCHEMA_REPLAY_V26,
        } or wire_schema != 2:
            raise DomainSerializationError(
                "invalid_event_schema_version", "$.schema_version"
            )
    if details_kind == "resource_pressure_recorded":
        if value.schema_version not in {
            EVENT_SCHEMA_REPLAY_V26,
            EVENT_SCHEMA_REPLAY_V29,
        } or wire_schema != 2:
            raise DomainSerializationError(
                "invalid_event_schema_version", "$.schema_version"
            )
    if details_kind == "disaster_resolved":
        if value.schema_version != EVENT_SCHEMA_REPLAY_V26 or wire_schema != 2:
            raise DomainSerializationError(
                "invalid_event_schema_version", "$.schema_version"
            )
    if details_kind in {"measurement_taken", "instrument_calibrated"}:
        if value.schema_version not in {
            EVENT_SCHEMA_REPLAY_V24,
            EVENT_SCHEMA_REPLAY_V25,
            EVENT_SCHEMA_REPLAY_V28,
            EVENT_SCHEMA_REPLAY_V29,
        } or wire_schema != 2:
            raise DomainSerializationError(
                "invalid_event_schema_version", "$.schema_version"
            )
    if details_kind in {
        "project_created",
        "project_contributed",
        "project_shortage",
        "project_abandoned",
        "project_completed",
    } and value.schema_version not in {
        EVENT_SCHEMA_REPLAY_V19,
        EVENT_SCHEMA_REPLAY_V20,
        EVENT_SCHEMA_REPLAY_V21,
        EVENT_SCHEMA_REPLAY_V22,
        EVENT_SCHEMA_REPLAY_V23,
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind in {
        "public_good_benefit",
        "public_good_maintained",
        "public_good_opposed",
    } and value.schema_version not in {
        EVENT_SCHEMA_REPLAY_V20,
        EVENT_SCHEMA_REPLAY_V21,
        EVENT_SCHEMA_REPLAY_V22,
        EVENT_SCHEMA_REPLAY_V23,
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind in {
        "season_changed",
        "temperature_band_changed",
        "resource_node_depleted",
        "resource_node_recovered",
        "environmental_hazard_started",
        "environmental_hazard_ended",
    } and value.schema_version not in {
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
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind in {
        "resource_harvested",
        "craft_started",
        "item_crafted",
        "structure_built",
        "structure_repaired",
        "item_stored",
    } and value.schema_version not in {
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
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind in {
        "artifact_created",
        "artifact_modified",
        "artifact_moved",
        "artifact_destroyed",
        "artifact_copied",
        "artifact_annotated",
        "artifact_damaged",
        "artifact_partially_lost",
    } and value.schema_version not in {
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
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind in {
        "artifact_copied",
        "artifact_annotated",
        "artifact_damaged",
        "artifact_partially_lost",
    } and value.schema_version not in {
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
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind in {
        "agent_created",
        "agent_entered_world",
        "lifecycle_stage_changed",
    } and value.schema_version not in {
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
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind == "agent_initialization_recorded" and value.schema_version not in {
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
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )

    if details_kind in {
        "repository_established",
        "repository_member_deposited",
        "repository_member_retrieved",
        "repository_maintained",
        "repository_indexed",
        "repository_neglected",
    } and value.schema_version not in {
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
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind in {
        "corpse_custody_opened",
        "taken_from_corpse",
        "possession_claim_asserted",
    } and value.schema_version not in {
        EVENT_SCHEMA_REPLAY_V16,
        EVENT_SCHEMA_REPLAY_V17,
        EVENT_SCHEMA_REPLAY_V18,
        EVENT_SCHEMA_REPLAY_V19,
        EVENT_SCHEMA_REPLAY_V20,
        EVENT_SCHEMA_REPLAY_V21,
        EVENT_SCHEMA_REPLAY_V22,
        EVENT_SCHEMA_REPLAY_V23,
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind == "commitment_declared" and value.schema_version not in {
        EVENT_SCHEMA_REPLAY_V17,
        EVENT_SCHEMA_REPLAY_V18,
        EVENT_SCHEMA_REPLAY_V19,
        EVENT_SCHEMA_REPLAY_V20,
        EVENT_SCHEMA_REPLAY_V21,
        EVENT_SCHEMA_REPLAY_V22,
        EVENT_SCHEMA_REPLAY_V23,
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        _LOG.error(
            "event_kind_schema_mismatch kind=%s reason_code=%s",
            details_kind,
            "invalid_event_schema_version",
        )
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind in {
        "exchange_proposed",
        "exchange_withdrawn",
        "exchange_completed",
    } and value.schema_version not in {
        EVENT_SCHEMA_REPLAY_V18,
        EVENT_SCHEMA_REPLAY_V19,
        EVENT_SCHEMA_REPLAY_V20,
        EVENT_SCHEMA_REPLAY_V21,
        EVENT_SCHEMA_REPLAY_V22,
        EVENT_SCHEMA_REPLAY_V23,
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        _LOG.error(
            "event_kind_schema_mismatch kind=%s reason_code=%s",
            details_kind,
            "invalid_event_schema_version",
        )
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind == "experiment_resolved" and value.schema_version not in {
        EVENT_SCHEMA_REPLAY_V15,
        EVENT_SCHEMA_REPLAY_V16,
        EVENT_SCHEMA_REPLAY_V17,
        EVENT_SCHEMA_REPLAY_V18,
        EVENT_SCHEMA_REPLAY_V19,
        EVENT_SCHEMA_REPLAY_V20,
        EVENT_SCHEMA_REPLAY_V21,
        EVENT_SCHEMA_REPLAY_V22,
        EVENT_SCHEMA_REPLAY_V23,
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind == "contact_recorded" and value.schema_version not in {
        EVENT_SCHEMA_REPLAY_V22,
        EVENT_SCHEMA_REPLAY_V23,
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    if details_kind == "kinship_edge_recorded" and value.schema_version not in {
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
        EVENT_SCHEMA_REPLAY_V27,
        EVENT_SCHEMA_REPLAY_V24,
        EVENT_SCHEMA_REPLAY_V25,
        EVENT_SCHEMA_REPLAY_V28,
        EVENT_SCHEMA_REPLAY_V29,
    }:
        raise DomainSerializationError(
            "invalid_event_schema_version",
            "$.schema_version",
        )
    payload: dict[str, Any] = {
        "actor_id": None if value.actor_id is None else value.actor_id.value,
        "details": _encode_event_details(value.details),
        "event_id": value.event_id.value,
        "event_type": value.event_type,
        "request_id": value.request_id.value,
        "resulting_revision": value.resulting_revision.value,
        "run_id": value.run_id,
        "schema_version": value.schema_version,
        "sequence": value.sequence,
        "target_id": None if value.target_id is None else value.target_id.value,
        "tick": value.tick,
        "world_id": value.world_id.value,
    }
    if value.cause is not None:
        payload["cause"] = _encode_event_cause(value.cause)
    if value.occurrence is not None:
        payload["occurrence"] = {
            "affected_entity_ids": [
                item.value for item in value.occurrence.affected_entity_ids
            ],
            "destination_location_id": (
                None
                if value.occurrence.destination_location_id is None
                else value.occurrence.destination_location_id.value
            ),
            "origin_location_id": (
                None
                if value.occurrence.origin_location_id is None
                else value.occurrence.origin_location_id.value
            ),
            "private_recipient_ids": [
                item.value for item in value.occurrence.private_recipient_ids
            ],
        }
    return payload


def _encode_event_cause(cause: object) -> dict[str, Any]:
    match cause:
        case ActionCause(request_id=request_id, actor_id=actor_id):
            return {
                "actor_id": actor_id.value,
                "kind": "action",
                "request_id": request_id.value,
            }
        case SystemCause(
            cause_id=cause_id,
            effect_family=effect_family,
            entity_id=entity_id,
            family_ordinal=family_ordinal,
        ):
            return {
                "cause_id": cause_id.value,
                "effect_family": effect_family.value,
                "entity_id": entity_id.value,
                "family_ordinal": family_ordinal,
                "kind": "system",
            }
        case _:
            raise DomainSerializationError("unsupported_type", "$.cause")


def _decode_event_cause(data: dict[str, Any], *, path: str) -> object:
    if "kind" not in data or not isinstance(data["kind"], str):
        raise DomainSerializationError("invalid_fields", path)
    kind = data["kind"]
    fields = {key: value for key, value in data.items() if key != "kind"}
    if kind == "action":
        _require_keys(fields, {"request_id", "actor_id"}, path=path)
        return ActionCause(
            RequestId(_str_field(fields, "request_id", path=path)),
            EntityId(_str_field(fields, "actor_id", path=path)),
        )
    if kind == "system":
        _require_keys(
            fields,
            {"cause_id", "effect_family", "entity_id", "family_ordinal"},
            path=path,
        )
        return SystemCause(
            RequestId(_str_field(fields, "cause_id", path=path)),
            SystemEffectFamily(_str_field(fields, "effect_family", path=path)),
            EntityId(_str_field(fields, "entity_id", path=path)),
            _int_field(fields, "family_ordinal", path=path),
        )
    raise DomainSerializationError("unknown_type", f"{path}.kind")


def _decode_world_event(
    data: dict[str, Any], *, path: str, wire_schema: int = 1
) -> WorldEvent:
    # Legacy schema-v1 audit shape: identity + details only.
    legacy_keys = {"event_id", "request_id", "world_id", "revision", "details"}
    replay_keys = {
        "event_id",
        "run_id",
        "world_id",
        "tick",
        "sequence",
        "request_id",
        "resulting_revision",
        "schema_version",
        "details",
        "actor_id",
        "target_id",
        "event_type",
        "cause",
        "occurrence",
    }
    keys = set(data)
    details_raw = data.get("details")
    if not isinstance(details_raw, dict):
        raise DomainSerializationError("invalid_object", f"{path}.details")
    try:
        if keys == legacy_keys or (
            keys == legacy_keys | {"event_type"} and "schema_version" not in data
        ):
            _require_keys(data, legacy_keys, path=path)
            event_id_value = _str_field(data, "event_id", path=path)
            details = require_event_details(
                _decode_event_details(
                    details_raw,
                    path=f"{path}.details",
                    schema_version=EVENT_SCHEMA_AUDIT_V1,
                    speaker_id=EntityId("legacy-audit-speaker"),
                    event_id=event_id_value,
                )
            )
            # Legacy under-specified events remain immutable audit records.
            return WorldEvent(
                event_id=EventId(event_id_value),
                run_id="legacy-audit",
                world_id=WorldId(_str_field(data, "world_id", path=path)),
                tick=0,
                sequence=0,
                request_id=RequestId(_str_field(data, "request_id", path=path)),
                resulting_revision=WorldRevision(
                    _int_field(data, "revision", path=path)
                ),
                schema_version=EVENT_SCHEMA_AUDIT_V1,
                details=details,
                actor_id=None,
                target_id=target_id_for_details(details),
            )
        required = replay_keys - {"event_type", "cause", "occurrence"}
        expected = required | ({"event_type"} if "event_type" in data else set())
        expected = expected | ({"cause"} if "cause" in data else set())
        expected = expected | ({"occurrence"} if "occurrence" in data else set())
        _require_keys(data, expected, path=path)
        if keys - replay_keys:
            raise DomainSerializationError("invalid_fields", path)
        schema_version = _int_field(data, "schema_version", path=path)
        if schema_version not in {
            EVENT_SCHEMA_AUDIT_V1,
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
        }:
            raise DomainSerializationError("unsupported_schema_version", path)
        actor_raw = data["actor_id"]
        target_raw = data["target_id"]
        if actor_raw is None:
            actor_id = None
        else:
            actor_id = EntityId(_optional_actor(actor_raw, path))
        if target_raw is None:
            target_id = None
        else:
            target_id = EntityId(_optional_actor(target_raw, path))
        event_id_value = _str_field(data, "event_id", path=path)
        details = require_event_details(
            _decode_event_details(
                details_raw,
                path=f"{path}.details",
                schema_version=schema_version,
                speaker_id=actor_id,
                event_id=event_id_value,
            )
        )
        if wire_schema == SCHEMA_VERSION and type(details) in {
            MeasurementTaken,
            InstrumentCalibrated,
        }:
            raise DomainSerializationError(
                "unsupported_schema_version", f"{path}.details"
            )
        cause = None
        if "cause" in data:
            cause_raw = data["cause"]
            if not isinstance(cause_raw, dict):
                raise DomainSerializationError("invalid_object", f"{path}.cause")
            cause = _decode_event_cause(cause_raw, path=f"{path}.cause")
        occurrence = None
        if "occurrence" in data:
            occurrence_raw = data["occurrence"]
            if not isinstance(occurrence_raw, dict):
                raise DomainSerializationError("invalid_object", f"{path}.occurrence")
            occurrence = _decode_occurrence_context(
                occurrence_raw, path=f"{path}.occurrence"
            )
        event = WorldEvent(
            event_id=EventId(event_id_value),
            run_id=_str_field(data, "run_id", path=path),
            world_id=WorldId(_str_field(data, "world_id", path=path)),
            tick=_int_field(data, "tick", path=path),
            sequence=_int_field(data, "sequence", path=path),
            request_id=RequestId(_str_field(data, "request_id", path=path)),
            resulting_revision=WorldRevision(
                _int_field(data, "resulting_revision", path=path)
            ),
            schema_version=schema_version,
            details=details,
            actor_id=actor_id,
            target_id=target_id,
            cause=cause,  # type: ignore[arg-type]
            occurrence=occurrence,
        )
        if "event_type" in data and data["event_type"] != event.event_type:
            raise DomainSerializationError("invalid_fields", f"{path}.event_type")
        return event
    except (TypeError, ValueError) as exc:
        if isinstance(exc, DomainSerializationError):
            raise
        raise DomainSerializationError("invalid_model", path) from exc


def _optional_actor(raw: object, path: str) -> str:
    if not isinstance(raw, str):
        raise DomainSerializationError("invalid_string", path)
    return raw


def _encode_export(value: SimulationExport, *, wire_schema: int = 1) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "derivation_version": value.metadata.derivation_version,
        "llm_replay": value.metadata.llm_replay,
        "run_id": value.metadata.run_id.value,
        "seed": value.metadata.seed,
    }
    if value.metadata.stochastic_identity is not None:
        metadata["stochastic_identity"] = value.metadata.stochastic_identity.value
    return {
        "events": [
            _encode_world_event(event, wire_schema=wire_schema)
            for event in value.events
        ],
        "metadata": metadata,
    }


def _decode_export(
    data: dict[str, Any], *, path: str, wire_schema: int = 1
) -> SimulationExport:
    _require_keys(data, {"metadata", "events"}, path=path)
    metadata = data["metadata"]
    events_raw = data["events"]
    if not isinstance(metadata, dict):
        raise DomainSerializationError("invalid_object", f"{path}.metadata")
    if not isinstance(events_raw, list):
        raise DomainSerializationError("invalid_array", f"{path}.events")
    required = {"run_id", "seed", "derivation_version", "llm_replay"}
    _require_keys(metadata, required, path=f"{path}.metadata")
    allowed = required | {"stochastic_identity"}
    if set(metadata) - allowed:
        raise DomainSerializationError("invalid_fields", f"{path}.metadata")
    llm_replay = metadata["llm_replay"]
    if llm_replay != LLM_REPLAY_REQUIREMENT:
        raise DomainSerializationError("invalid_model", f"{path}.metadata.llm_replay")
    try:
        from simulation.models import StochasticIdentity

        stochastic = None
        if "stochastic_identity" in metadata:
            stochastic = StochasticIdentity(
                _str_field(metadata, "stochastic_identity", path=f"{path}.metadata")
            )
        events = tuple(
            _decode_world_event(
                item, path=f"{path}.events[{index}]", wire_schema=wire_schema
            )
            for index, item in enumerate(events_raw)
            if _ensure_dict(item, path=f"{path}.events[{index}]") or True
        )
        return SimulationExport(
            metadata=ExportMetadata(
                run_id=RunId(_str_field(metadata, "run_id", path=f"{path}.metadata")),
                seed=_int_field(metadata, "seed", path=f"{path}.metadata"),
                derivation_version=_str_field(
                    metadata, "derivation_version", path=f"{path}.metadata"
                ),
                llm_replay=LLM_REPLAY_REQUIREMENT,
                stochastic_identity=stochastic,
            ),
            events=events,
        )
    except DomainSerializationError:
        raise
    except (TypeError, ValueError) as exc:
        raise DomainSerializationError("invalid_model", path) from exc


def possession_legitimacy_checkpoint_payload(
    ledgers: Mapping[str, object], *, codec: str
) -> dict[str, object]:
    """Owner-id map of legitimacy ledgers. Omitted unless codec is v13."""
    if codec != "v13":
        return {}
    from agents.cognition.possession_legitimacy import PossessionLegitimacyLedger

    if isinstance(ledgers, (str, bytes)) or not isinstance(ledgers, Mapping):
        raise TypeError("ledgers must be a mapping")
    encoded: dict[str, object] = {}
    for owner_key in sorted(ledgers):
        ledger = ledgers[owner_key]
        if (
            not isinstance(owner_key, str)
            or type(ledger) is not PossessionLegitimacyLedger
        ):
            raise TypeError("ledgers must map owner id to PossessionLegitimacyLedger")
        if ledger.owner_id.value != owner_key:
            raise ValueError("possession_legitimacy owner_id mismatch")
        encoded[owner_key] = _encode_possession_ledger(ledger)
    return {"possession_legitimacy": encoded}


def decode_possession_legitimacy_checkpoint(
    payload: Mapping[str, object], *, codec: str
) -> dict[str, object]:
    """Decode v13 ledgers. Older codecs have no field and yield an empty map."""
    if codec != "v13":
        if "possession_legitimacy" in payload:
            raise DomainSerializationError(
                "possession_legitimacy_requires_codec_v13", "$.possession_legitimacy"
            )
        return {}
    if "possession_legitimacy" not in payload:
        raise DomainSerializationError("invalid_fields", "$")
    raw = payload["possession_legitimacy"]
    if not isinstance(raw, dict):
        raise DomainSerializationError("invalid_object", "$.possession_legitimacy")
    from agents.cognition.possession_legitimacy import PossessionLegitimacyLedger
    from agents.models import AgentId

    decoded: dict[str, object] = {}
    for owner_key, row in raw.items():
        if not isinstance(owner_key, str) or not isinstance(row, dict):
            raise DomainSerializationError(
                "invalid_object", f"$.possession_legitimacy.{owner_key}"
            )
        ledger = _decode_possession_ledger(
            row,
            owner_id=AgentId(owner_key),
            path=f"$.possession_legitimacy.{owner_key}",
        )
        if type(ledger) is not PossessionLegitimacyLedger:
            raise DomainSerializationError("invalid_model", "$.possession_legitimacy")
        decoded[owner_key] = ledger
    return decoded


def _encode_possession_ledger(ledger: object) -> dict[str, object]:
    from agents.cognition.possession_legitimacy import PossessionLegitimacyLedger

    if type(ledger) is not PossessionLegitimacyLedger:
        raise TypeError("ledger must be PossessionLegitimacyLedger")
    claims: list[dict[str, object]] = []
    for note in ledger.claims:
        row: dict[str, object] = {
            "tick": note.tick,
            "decedent_id": note.decedent_id.value,
            "claimant_id": note.claimant_id.value,
            "doctrine": note.doctrine,
        }
        if note.item_id is not None:
            row["item_id"] = note.item_id.value
        claims.append(row)
    payload: dict[str, object] = {
        "supports": [
            {"doctrine": doctrine, "count": count}
            for doctrine, count in ledger.supports
        ],
        "claims": claims,
        "sanctions": [
            {
                "tick": note.tick,
                "decedent_id": note.decedent_id.value,
                "target_id": note.target_id.value,
                "token": note.token,
            }
            for note in ledger.sanctions
        ],
    }
    if ledger.witnessed_take_decedents:
        payload["witnessed_take_decedents"] = list(ledger.witnessed_take_decedents)
    return payload


def _decode_possession_ledger(
    data: Mapping[str, Any], *, owner_id: object, path: str
) -> object:
    from agents.cognition.possession_legitimacy import (
        PossessionClaimNote,
        PossessionLegitimacyLedger,
        PossessionSanctionNote,
    )
    from world.identifiers import EntityId

    _require_keys(
        data,
        {"supports", "claims", "sanctions"},
        path=path,
        optional={"witnessed_take_decedents"},
    )
    supports_raw = data["supports"]
    claims_raw = data["claims"]
    sanctions_raw = data["sanctions"]
    if not isinstance(supports_raw, list) or not isinstance(claims_raw, list):
        raise DomainSerializationError("invalid_array", path)
    if not isinstance(sanctions_raw, list):
        raise DomainSerializationError("invalid_array", path)
    supports: list[tuple[str, int]] = []
    for index, row in enumerate(supports_raw):
        if not isinstance(row, dict):
            raise DomainSerializationError(
                "invalid_object", f"{path}.supports[{index}]"
            )
        _require_keys(row, {"doctrine", "count"}, path=f"{path}.supports[{index}]")
        supports.append(
            (
                _str_field(row, "doctrine", path=f"{path}.supports[{index}]"),
                _int_field(row, "count", path=f"{path}.supports[{index}]"),
            )
        )
    claims: list[PossessionClaimNote] = []
    for index, row in enumerate(claims_raw):
        if not isinstance(row, dict):
            raise DomainSerializationError("invalid_object", f"{path}.claims[{index}]")
        _require_keys(
            row,
            {"tick", "decedent_id", "claimant_id", "doctrine"},
            path=f"{path}.claims[{index}]",
            optional={"item_id"},
        )
        item_raw = row.get("item_id")
        claims.append(
            PossessionClaimNote(
                _int_field(row, "tick", path=f"{path}.claims[{index}]"),
                EntityId(
                    _str_field(row, "decedent_id", path=f"{path}.claims[{index}]")
                ),
                EntityId(
                    _str_field(row, "claimant_id", path=f"{path}.claims[{index}]")
                ),
                _str_field(row, "doctrine", path=f"{path}.claims[{index}]"),
                None
                if item_raw is None
                else EntityId(
                    _str_field(row, "item_id", path=f"{path}.claims[{index}]")
                ),
            )
        )
    sanctions: list[PossessionSanctionNote] = []
    for index, row in enumerate(sanctions_raw):
        if not isinstance(row, dict):
            raise DomainSerializationError(
                "invalid_object", f"{path}.sanctions[{index}]"
            )
        _require_keys(
            row,
            {"tick", "decedent_id", "target_id", "token"},
            path=f"{path}.sanctions[{index}]",
        )
        sanctions.append(
            PossessionSanctionNote(
                _int_field(row, "tick", path=f"{path}.sanctions[{index}]"),
                EntityId(
                    _str_field(row, "decedent_id", path=f"{path}.sanctions[{index}]")
                ),
                EntityId(
                    _str_field(row, "target_id", path=f"{path}.sanctions[{index}]")
                ),
                _str_field(row, "token", path=f"{path}.sanctions[{index}]"),
            )
        )
    witnessed_raw = data.get("witnessed_take_decedents", [])
    if not isinstance(witnessed_raw, list) or not all(
        type(item) is str for item in witnessed_raw
    ):
        raise DomainSerializationError(
            "invalid_array", f"{path}.witnessed_take_decedents"
        )
    return PossessionLegitimacyLedger(
        owner_id,  # type: ignore[arg-type]
        supports=tuple(supports),
        claims=tuple(claims),
        sanctions=tuple(sanctions),
        witnessed_take_decedents=tuple(witnessed_raw),
    )


def structured_commitments_checkpoint_payload(
    ledgers: Mapping[str, object], *, codec: str
) -> dict[str, object]:
    """Owner-id map of commitment ledgers. Omitted unless codec is v14 or v15."""
    if codec not in {"v14", "v15", "v16", "v17", "v18"}:
        return {}
    if codec in {"v15", "v16", "v17", "v18"}:
        _LOG.debug("codec_superset codec=%s", codec)
    from agents.cognition.structured_commitments import StructuredCommitmentLedger

    if isinstance(ledgers, (str, bytes)) or not isinstance(ledgers, Mapping):
        raise TypeError("ledgers must be a mapping")
    encoded: dict[str, object] = {}
    for owner_key in sorted(ledgers):
        ledger = ledgers[owner_key]
        if (
            not isinstance(owner_key, str)
            or type(ledger) is not StructuredCommitmentLedger
        ):
            raise TypeError("ledgers must map owner id to StructuredCommitmentLedger")
        if ledger.owner_id.value != owner_key:
            raise ValueError("structured_commitments owner_id mismatch")
        encoded[owner_key] = _encode_commitment_ledger(ledger)
    return {"structured_commitments": encoded}


def decode_structured_commitments_checkpoint(
    payload: Mapping[str, object], *, codec: str
) -> dict[str, object]:
    """Decode v14 or v15 ledgers. Older codecs reject the key."""
    if codec not in {"v14", "v15", "v16", "v17", "v18"}:
        if "structured_commitments" in payload:
            raise DomainSerializationError(
                "structured_commitments_requires_codec_v14",
                "$.structured_commitments",
            )
        return {}
    if "structured_commitments" not in payload:
        raise DomainSerializationError("invalid_fields", "$")
    raw = payload["structured_commitments"]
    if not isinstance(raw, dict):
        raise DomainSerializationError("invalid_object", "$.structured_commitments")
    from agents.cognition.structured_commitments import StructuredCommitmentLedger
    from agents.models import AgentId

    decoded: dict[str, object] = {}
    for owner_key, row in raw.items():
        if not isinstance(owner_key, str) or not isinstance(row, dict):
            raise DomainSerializationError(
                "invalid_object", f"$.structured_commitments.{owner_key}"
            )
        ledger = _decode_commitment_ledger(
            row,
            owner_id=AgentId(owner_key),
            path=f"$.structured_commitments.{owner_key}",
        )
        if type(ledger) is not StructuredCommitmentLedger:
            raise DomainSerializationError("invalid_model", "$.structured_commitments")
        decoded[owner_key] = ledger
    return decoded


def _encode_commitment_ledger(ledger: object) -> dict[str, object]:
    from agents.cognition.structured_commitments import StructuredCommitmentLedger

    if type(ledger) is not StructuredCommitmentLedger:
        raise TypeError("ledger must be StructuredCommitmentLedger")
    return {
        "max_open_interpretations": ledger.max_open_interpretations,
        "interpretations": [
            _encode_commitment_row(row) for row in ledger.interpretations
        ],
    }


def _encode_commitment_row(row: object) -> dict[str, object]:
    from agents.cognition.structured_commitments import CommitmentInterpretation

    if type(row) is not CommitmentInterpretation:
        raise TypeError("row must be CommitmentInterpretation")
    return {
        "local_id": row.local_id,
        "source_event_ids": list(row.source_event_ids),
        "parties": list(row.parties),
        "debtor_id": row.debtor_id,
        "creditor_id": row.creditor_id,
        "kind": row.kind,
        "owed_by": row.owed_by,
        "item_kind": row.item_kind,
        "service": row.service,
        "quantity": row.quantity,
        "now_item_kind": row.now_item_kind,
        "due_kind": row.due_kind,
        "due_tick": row.due_tick,
        "created_tick": row.created_tick,
        "status": row.status,
        "now_matched": row.now_matched,
        "matched_quantity": row.matched_quantity,
        "confidence": row.confidence,
        "memory_trace_ids": list(row.memory_trace_ids),
        "revisions": [
            {
                "tick": revision.tick,
                "debtor_id": revision.debtor_id,
                "creditor_id": revision.creditor_id,
                "kind": revision.kind,
                "owed_by": revision.owed_by,
                "item_kind": revision.item_kind,
                "service": revision.service,
                "quantity": revision.quantity,
                "now_item_kind": revision.now_item_kind,
                "due_kind": revision.due_kind,
                "due_tick": revision.due_tick,
                "status": revision.status,
            }
            for revision in row.revisions
        ],
        "sanction": row.sanction,
    }


def _decode_commitment_ledger(
    data: Mapping[str, object], *, owner_id: object, path: str
) -> object:
    from agents.cognition.structured_commitments import (
        CommitmentInterpretation,
        CommitmentRevision,
        StructuredCommitmentLedger,
    )

    _require_keys(data, {"max_open_interpretations", "interpretations"}, path=path)
    raw_rows = data["interpretations"]
    if not isinstance(raw_rows, list):
        raise DomainSerializationError("invalid_array", f"{path}.interpretations")
    rows: list[CommitmentInterpretation] = []
    for index, raw in enumerate(raw_rows):
        if not isinstance(raw, dict):
            raise DomainSerializationError(
                "invalid_object", f"{path}.interpretations[{index}]"
            )
        row_path = f"{path}.interpretations[{index}]"
        _require_keys(
            raw,
            {
                "local_id",
                "source_event_ids",
                "parties",
                "debtor_id",
                "creditor_id",
                "kind",
                "owed_by",
                "item_kind",
                "service",
                "quantity",
                "now_item_kind",
                "due_kind",
                "due_tick",
                "created_tick",
                "status",
                "now_matched",
                "matched_quantity",
                "confidence",
                "memory_trace_ids",
                "revisions",
                "sanction",
            },
            path=row_path,
        )
        parties = raw["parties"]
        if (
            not isinstance(parties, list)
            or len(parties) != 2
            or any(type(item) is not str for item in parties)
        ):
            raise DomainSerializationError("invalid_array", f"{row_path}.parties")
        revisions_raw = raw["revisions"]
        if not isinstance(revisions_raw, list):
            raise DomainSerializationError("invalid_array", f"{row_path}.revisions")
        revisions: list[CommitmentRevision] = []
        for revision_index, revision in enumerate(revisions_raw):
            if not isinstance(revision, dict):
                raise DomainSerializationError(
                    "invalid_object", f"{row_path}.revisions[{revision_index}]"
                )
            revisions.append(
                CommitmentRevision(
                    _int_field(
                        revision,
                        "tick",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    _str_field(
                        revision,
                        "debtor_id",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    _str_field(
                        revision,
                        "creditor_id",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    _str_field(
                        revision, "kind", path=f"{row_path}.revisions[{revision_index}]"
                    ),
                    _str_field(
                        revision,
                        "owed_by",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    _str_field(
                        revision,
                        "item_kind",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    _str_field(
                        revision,
                        "service",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    _int_field(
                        revision,
                        "quantity",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    _str_field(
                        revision,
                        "now_item_kind",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    _str_field(
                        revision,
                        "due_kind",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    revision.get("due_tick")
                    if revision.get("due_tick") is None
                    else _int_field(
                        revision,
                        "due_tick",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                    _str_field(
                        revision,
                        "status",
                        path=f"{row_path}.revisions[{revision_index}]",
                    ),
                )
            )
        source_ids = raw["source_event_ids"]
        traces = raw["memory_trace_ids"]
        if not isinstance(source_ids, list) or not all(
            type(item) is str for item in source_ids
        ):
            raise DomainSerializationError(
                "invalid_array", f"{row_path}.source_event_ids"
            )
        if not isinstance(traces, list) or not all(
            type(item) is str for item in traces
        ):
            raise DomainSerializationError(
                "invalid_array", f"{row_path}.memory_trace_ids"
            )
        due_tick = raw["due_tick"]
        rows.append(
            CommitmentInterpretation(
                _int_field(raw, "local_id", path=row_path),
                tuple(source_ids),
                (parties[0], parties[1]),
                _str_field(raw, "debtor_id", path=row_path),
                _str_field(raw, "creditor_id", path=row_path),
                _str_field(raw, "kind", path=row_path),
                _str_field(raw, "owed_by", path=row_path),
                _str_field(raw, "item_kind", path=row_path),
                _str_field(raw, "service", path=row_path),
                _int_field(raw, "quantity", path=row_path),
                _str_field(raw, "now_item_kind", path=row_path),
                _str_field(raw, "due_kind", path=row_path),
                None
                if due_tick is None
                else _int_field(raw, "due_tick", path=row_path),
                _int_field(raw, "created_tick", path=row_path),
                _str_field(raw, "status", path=row_path),
                raw["now_matched"] is True,
                _int_field(raw, "matched_quantity", path=row_path),
                raw["confidence"]
                if isinstance(raw["confidence"], (int, float))
                else 0.0,
                tuple(traces),
                tuple(revisions),
                _str_field(raw, "sanction", path=row_path),
            )
        )
    return StructuredCommitmentLedger(
        owner_id,  # type: ignore[arg-type]
        _int_field(data, "max_open_interpretations", path=path),
        tuple(rows),
    )


def subjective_valuation_checkpoint_payload(
    valuations: Mapping[str, object],
    scarcity: Mapping[str, object],
    *,
    codec: str,
) -> dict[str, object]:
    """Owner maps of private ledgers. Present on codec v15 and v16."""
    if codec not in {"v15", "v16", "v17", "v18"}:
        return {}
    from agents.cognition.scarcity_beliefs import ScarcityBeliefLedger
    from agents.cognition.subjective_value import SubjectiveValuationLedger

    return {
        "subjective_valuations": _encode_owner_ledgers(
            valuations,
            SubjectiveValuationLedger,
            _encode_valuation_ledger,
            field_name="subjective_valuations",
        ),
        "scarcity_beliefs": _encode_owner_ledgers(
            scarcity,
            ScarcityBeliefLedger,
            _encode_scarcity_ledger,
            field_name="scarcity_beliefs",
        ),
    }


def decode_subjective_valuation_checkpoint(
    payload: Mapping[str, object], *, codec: str
) -> dict[str, dict[str, object]]:
    """Decode v15 or v16 ledgers. Older codecs reject either key."""
    present = [
        key for key in ("subjective_valuations", "scarcity_beliefs") if key in payload
    ]
    if codec not in {"v15", "v16", "v17", "v18"}:
        if present:
            raise DomainSerializationError(
                "subjective_valuation_requires_codec_v15",
                f"$.{present[0]}",
            )
        return {"subjective_valuations": {}, "scarcity_beliefs": {}}
    from agents.cognition.scarcity_beliefs import ScarcityBeliefLedger
    from agents.cognition.subjective_value import SubjectiveValuationLedger

    return {
        "subjective_valuations": _decode_owner_ledgers(
            payload,
            "subjective_valuations",
            SubjectiveValuationLedger,
            _decode_valuation_ledger,
        ),
        "scarcity_beliefs": _decode_owner_ledgers(
            payload,
            "scarcity_beliefs",
            ScarcityBeliefLedger,
            _decode_scarcity_ledger,
        ),
    }


def acceptance_memories_checkpoint_payload(
    memories: Mapping[str, object], *, codec: str
) -> dict[str, object]:
    """Owner map of acceptance ledgers. Present only on codec v16."""
    owner_count = len(memories) if isinstance(memories, Mapping) else 0
    if codec not in {"v16", "v17", "v18"}:
        _LOG.debug(
            "acceptance_memories omitted codec=%s owner_count=%s",
            codec,
            owner_count,
        )
        return {}
    if isinstance(memories, (str, bytes)) or not isinstance(memories, Mapping):
        raise TypeError("acceptance_memories must be a mapping")
    encoded: dict[str, object] = {}
    for owner_key in sorted(memories):
        ledger = memories[owner_key]
        if not isinstance(owner_key, str):
            raise TypeError("acceptance_memories owner id must be str")
        if getattr(getattr(ledger, "owner_id", None), "value", None) != owner_key:
            raise ValueError("acceptance_memories owner_id mismatch")
        encoded[owner_key] = _encode_acceptance_ledger(ledger)
    _LOG.debug("acceptance_memories encoded owner_count=%s", len(encoded))
    return {"acceptance_memories": encoded}


def decode_acceptance_memories_checkpoint(
    payload: Mapping[str, object], *, codec: str
) -> dict[str, object]:
    """Decode v16 acceptance ledgers. Older codecs reject the key."""
    if codec not in {"v16", "v17", "v18"}:
        if "acceptance_memories" in payload:
            _LOG.warning(
                "acceptance_memories present on pre-v16 payload codec=%s",
                codec,
            )
            raise DomainSerializationError(
                "acceptance_memories_requires_codec_v16",
                "$.acceptance_memories",
            )
        return {}
    raw = payload.get("acceptance_memories")
    if not isinstance(raw, dict):
        raise DomainSerializationError("invalid_object", "$.acceptance_memories")
    from agents.models import AgentId

    decoded: dict[str, object] = {}
    for owner_key, row in raw.items():
        if not isinstance(owner_key, str) or not isinstance(row, dict):
            raise DomainSerializationError(
                "invalid_object", f"$.acceptance_memories.{owner_key}"
            )
        decoded[owner_key] = _decode_acceptance_ledger(
            row,
            owner_id=AgentId(owner_key),
            path=f"$.acceptance_memories.{owner_key}",
        )
    _LOG.debug("acceptance_memories decoded owner_count=%s", len(decoded))
    return decoded


def _encode_acceptance_ledger(ledger: object) -> dict[str, object]:
    from agents.cognition.acceptance_memory import AcceptanceMemoryLedger

    if type(ledger) is not AcceptanceMemoryLedger:
        raise TypeError("ledger must be AcceptanceMemoryLedger")
    return {
        "fingerprints": [
            [
                source_tick,
                actor_id,
                counterparty_id,
                list(give_ids),
                list(take_ids),
            ]
            for (
                source_tick,
                actor_id,
                counterparty_id,
                give_ids,
                take_ids,
            ) in ledger.fingerprints
        ],
        "rows": [
            {
                "giver_ids": list(row.giver_ids),
                "item_kind": row.item_kind.value,
                "received_count": row.received_count,
                "tick": row.tick,
            }
            for row in ledger.rows
        ],
    }


def _decode_acceptance_ledger(
    data: Mapping[str, object], *, owner_id: object, path: str
) -> object:
    from agents.cognition.acceptance_memory import (
        AcceptanceMemoryLedger,
        AcceptanceMemoryRow,
    )
    from world.values import ItemKind

    if "rows" not in data or "fingerprints" not in data:
        raise DomainSerializationError("invalid_fields", path)
    raw_rows = data["rows"]
    raw_prints = data["fingerprints"]
    if not isinstance(raw_rows, list) or not isinstance(raw_prints, list):
        raise DomainSerializationError("invalid_array", path)
    rows = []
    for index, row in enumerate(raw_rows):
        if not isinstance(row, dict):
            raise DomainSerializationError("invalid_object", f"{path}.rows[{index}]")
        givers = row.get("giver_ids")
        if not isinstance(givers, list):
            raise DomainSerializationError(
                "invalid_array", f"{path}.rows[{index}].giver_ids"
            )
        rows.append(
            AcceptanceMemoryRow(
                ItemKind(str(row["item_kind"])),
                int(row["received_count"]),
                tuple(str(item) for item in givers),
                int(row["tick"]),
            )
        )
    fingerprints = []
    for index, item in enumerate(raw_prints):
        if not isinstance(item, list) or len(item) != 5:
            raise DomainSerializationError(
                "invalid_array", f"{path}.fingerprints[{index}]"
            )
        fingerprints.append(
            (
                int(item[0]),
                str(item[1]),
                str(item[2]),
                tuple(str(part) for part in item[3]),
                tuple(str(part) for part in item[4]),
            )
        )
    return AcceptanceMemoryLedger(
        owner_id,  # type: ignore[arg-type]
        rows=tuple(rows),
        fingerprints=tuple(fingerprints),
    )


def _encode_owner_ledgers(
    ledgers: Mapping[str, object],
    ledger_type: type,
    encode_one: Callable[[object], dict[str, object]],
    *,
    field_name: str,
) -> dict[str, object]:
    if isinstance(ledgers, (str, bytes)) or not isinstance(ledgers, Mapping):
        raise TypeError(f"{field_name} must be a mapping")
    encoded: dict[str, object] = {}
    for owner_key in sorted(ledgers):
        ledger = ledgers[owner_key]
        if not isinstance(owner_key, str) or type(ledger) is not ledger_type:
            raise TypeError(f"{field_name} must map owner id to {ledger_type.__name__}")
        owner = getattr(ledger, "owner_id", None)
        if not isinstance(owner, AgentId) or owner.value != owner_key:
            raise ValueError(f"{field_name} owner_id mismatch")
        encoded[owner_key] = encode_one(ledger)
    return encoded


def _decode_owner_ledgers(
    payload: Mapping[str, object],
    field_name: str,
    ledger_type: type,
    decode_one: Callable[..., object],
) -> dict[str, object]:
    if field_name not in payload:
        raise DomainSerializationError("invalid_fields", "$")
    raw = payload[field_name]
    if not isinstance(raw, dict):
        raise DomainSerializationError("invalid_object", f"$.{field_name}")
    from agents.models import AgentId

    decoded: dict[str, object] = {}
    for owner_key, row in raw.items():
        if not isinstance(owner_key, str) or not isinstance(row, dict):
            raise DomainSerializationError(
                "invalid_object", f"$.{field_name}.{owner_key}"
            )
        ledger = decode_one(
            row, owner_id=AgentId(owner_key), path=f"$.{field_name}.{owner_key}"
        )
        if type(ledger) is not ledger_type:
            raise DomainSerializationError("invalid_model", f"$.{field_name}")
        decoded[owner_key] = ledger
    return decoded


def _encode_valuation_ledger(ledger: object) -> dict[str, object]:
    from agents.cognition.subjective_value import SubjectiveValuationLedger

    if type(ledger) is not SubjectiveValuationLedger:
        raise TypeError("ledger must be SubjectiveValuationLedger")
    return {
        "kind_rows": [_encode_valuation_row(row) for row in ledger.kind_rows],
        "judgment_rows": [_encode_valuation_row(row) for row in ledger.judgment_rows],
        "max_judgments": ledger.max_judgments,
    }


def _encode_valuation_row(row: object) -> dict[str, object]:
    from agents.cognition.subjective_value import ValuationRow

    if type(row) is not ValuationRow:
        raise TypeError("row must be ValuationRow")
    payload: dict[str, object] = {
        "components": [
            {"amount": component.amount, "token": component.token}
            for component in row.components
        ],
        "item_kind": row.item_kind.value,
        "reference_kind": row.reference_kind.value,
        "reservation": row.reservation,
        "tick": row.tick,
    }
    if row.counterparty_id is not None:
        payload["counterparty_id"] = row.counterparty_id.value
    return payload


def _decode_valuation_ledger(
    data: dict[str, object], *, owner_id: object, path: str
) -> object:
    from agents.cognition.subjective_value import (
        SubjectiveValuationLedger,
    )

    _require_keys(data, {"kind_rows", "judgment_rows", "max_judgments"}, path=path)
    if "price" in data or "world_price" in data:
        raise DomainSerializationError("invalid_fields", path)
    return SubjectiveValuationLedger(
        owner_id,  # type: ignore[arg-type]
        tuple(
            _decode_valuation_row(row, path=f"{path}.kind_rows")
            for row in _dict_list(data["kind_rows"], path=f"{path}.kind_rows")
        ),
        tuple(
            _decode_valuation_row(row, path=f"{path}.judgment_rows")
            for row in _dict_list(data["judgment_rows"], path=f"{path}.judgment_rows")
        ),
        _int_field(data, "max_judgments", path=path),
    )


def _decode_valuation_row(data: dict[str, object], *, path: str) -> ValuationRow:
    from agents.cognition.subjective_value import ValuationComponent, ValuationRow
    from world.identifiers import EntityId
    from world.values import ItemKind

    _require_keys(
        data,
        {"components", "item_kind", "reference_kind", "reservation", "tick"},
        path=path,
        optional={"counterparty_id"},
    )
    components = tuple(
        ValuationComponent(
            _str_field(item, "token", path=path),
            _int_field(item, "amount", path=path),
        )
        for item in _dict_list(data["components"], path=f"{path}.components")
    )
    counterparty = data.get("counterparty_id")
    return ValuationRow(
        ItemKind(_str_field(data, "item_kind", path=path)),
        ItemKind(_str_field(data, "reference_kind", path=path)),
        _int_field(data, "reservation", path=path),
        components,
        _int_field(data, "tick", path=path),
        None if counterparty is None else EntityId(str(counterparty)),
    )


def _encode_scarcity_ledger(ledger: object) -> dict[str, object]:
    from agents.cognition.scarcity_beliefs import ScarcityBeliefLedger

    if type(ledger) is not ScarcityBeliefLedger:
        raise TypeError("ledger must be ScarcityBeliefLedger")
    return {
        "rows": [
            {
                "believed_local_count": row.believed_local_count,
                "item_kind": row.item_kind.value,
                "location_id": row.location_id.value,
                "tick": row.tick,
            }
            for row in ledger.rows
        ]
    }


def _decode_scarcity_ledger(
    data: dict[str, object], *, owner_id: object, path: str
) -> object:
    from agents.cognition.scarcity_beliefs import ScarcityBelief, ScarcityBeliefLedger
    from world.identifiers import EntityId
    from world.values import ItemKind

    _require_keys(data, {"rows"}, path=path)
    rows = tuple(
        ScarcityBelief(
            ItemKind(_str_field(row, "item_kind", path=path)),
            _int_field(row, "believed_local_count", path=path),
            EntityId(_str_field(row, "location_id", path=path)),
            _int_field(row, "tick", path=path),
        )
        for row in _dict_list(data["rows"], path=f"{path}.rows")
    )
    return ScarcityBeliefLedger(owner_id, rows)  # type: ignore[arg-type]


def _dict_list(value: object, *, path: str) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise DomainSerializationError("invalid_array", path)
    copied: list[dict[str, object]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise DomainSerializationError("invalid_object", f"{path}[{index}]")
        copied.append(item)
    return copied


def _encode_project_or_public_details(value: object) -> dict[str, Any]:
    payload: dict[str, Any] = {"kind": value.kind}  # type: ignore[attr-defined]
    for name in value.__slots__:  # type: ignore[attr-defined]
        if name == "kind":
            continue
        raw = getattr(value, name)
        if raw is None and name == "decay_millis":
            continue
        if raw is None and name in {"resulting_hunger", "resulting_thirst", "item_id"}:
            if name == "item_id":
                payload[name] = None
            continue
        if hasattr(raw, "value") and type(raw).__name__ == "EntityId":
            payload[name] = raw.value
        else:
            payload[name] = raw
    return payload


def _decode_project_or_public_details(
    kind: str, fields: dict[str, Any], *, path: str, schema_version: int
) -> object:
    if kind == "project_completed" and "decay_millis" in fields:
        if schema_version < EVENT_SCHEMA_REPLAY_V20:
            _LOG.warning(
                "decay_millis rejected on pre-v20 payload schema_version=%s",
                schema_version,
            )
            raise DomainSerializationError("unknown_field", path)
    builders = {
        "project_created": ProjectCreated,
        "project_contributed": ProjectContributed,
        "project_shortage": ProjectShortage,
        "project_abandoned": ProjectAbandoned,
        "project_completed": ProjectCompleted,
        "public_good_benefit": PublicGoodBenefit,
        "public_good_maintained": PublicGoodMaintained,
        "public_good_opposed": PublicGoodOpposed,
    }
    ctor = builders[kind]
    kwargs: dict[str, Any] = {}
    for field in dataclass_fields(ctor):
        name = field.name
        if name == "kind" or name not in fields:
            continue
        raw = fields[name]
        if name.endswith("_id") and raw is not None and name != "actor_id":
            kwargs[name] = EntityId(str(raw))
        elif name in {
            "actor_id",
            "location_id",
            "project_id",
            "structure_id",
            "item_id",
        }:
            kwargs[name] = None if raw is None else EntityId(str(raw))
        else:
            kwargs[name] = raw
    return ctor(**kwargs)
