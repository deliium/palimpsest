"""Immutable hierarchical scheduling contracts and canonical tick decisions.

The scheduler is a wire-only companion to ``runner-config-v67``. It selects
absolute-tick calendars for routine cognition, reflection opportunity, and
coarse analytics. Nothing here reads wall time, run ordinals, world state, or
subjective outputs, so one owner and tick always produce the same decision.

The receipt codec is canonical UTF-8 JSON with sorted keys, compact
separators, no duplicate keys, and byte-level round-trip verification. It
contains scheduling facts only: no observations, commands, memories, prompts,
or provider output.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from agents.cognition.fidelity import CognitiveFidelityDirective
from agents.cognition.routine_policies import RoutineWakeCue
from agents.models import AgentId
from simulation.event_driven_cognition import WakeReason

if TYPE_CHECKING:
    from simulation.runner_models import SimulationRunnerConfig

__all__ = [
    "HIERARCHICAL_SCHEDULER_SCHEMA_VERSION",
    "MAX_HIERARCHICAL_SCHEDULER_INTERVAL_TICKS",
    "MAX_SCHEDULER_DECISION_BYTES",
    "MAX_SCHEDULER_DECISION_ROWS",
    "MIN_HIERARCHICAL_SCHEDULER_INTERVAL_TICKS",
    "ROUTINE_DUE_REASON",
    "SCHEDULER_TICK_DECISION_SCHEMA_VERSION",
    "HierarchicalSchedulerSpec",
    "SchedulerDispatchClass",
    "SchedulerOwnerDecision",
    "SchedulerReason",
    "SchedulerSerializationError",
    "SchedulerTickDecision",
    "analytics_boundary_due",
    "decode_scheduler_tick_decision",
    "encode_scheduler_tick_decision",
    "observation_slot_due",
    "routine_wake_reason",
    "scheduler_tick_decision_document",
    "scheduler_tick_decision_from_document",
    "scheduler_tick_decision_sha256",
    "validate_scheduler_tick_decision",
    "validate_scheduler_tick_decision_for_config",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.hierarchical_scheduler")

HIERARCHICAL_SCHEDULER_SCHEMA_VERSION: Final[str] = "hierarchical-scheduler.v1"
SCHEDULER_TICK_DECISION_SCHEMA_VERSION: Final[str] = "scheduler-tick-decision-v1"

MIN_HIERARCHICAL_SCHEDULER_INTERVAL_TICKS: Final[int] = 1
MAX_HIERARCHICAL_SCHEDULER_INTERVAL_TICKS: Final[int] = 65536
MAX_SCHEDULER_DECISION_ROWS: Final[int] = 4096
MAX_SCHEDULER_DECISION_BYTES: Final[int] = 1_048_576

_SHA256_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")

ROUTINE_DUE_REASON: Final[str] = "routine_due"


class SchedulerDispatchClass(StrEnum):
    """Actual execution lane recorded for one screened owner."""

    IDLE = "idle"
    ORDINARY = "ordinary"
    ROUTINE_SHORTCUT = "routine_shortcut"


class SchedulerReason(StrEnum):
    """Closed scheduling reason vocabulary in canonical declaration order.

    The first ten values mirror ``WakeReason`` exactly. ``routine_due`` then
    denotes the periodic calendar trigger. Prefixed ``routine:`` values denote
    owner-local routine escalation cues that augment the native wake policy.
    """

    FIRST_OBSERVATION = WakeReason.FIRST_OBSERVATION.value
    THREAT = WakeReason.THREAT.value
    URGENT_DRIVE = WakeReason.URGENT_DRIVE.value
    SOCIAL_INTERACTION = WakeReason.SOCIAL_INTERACTION.value
    IMPORTANT_OBSERVATION = WakeReason.IMPORTANT_OBSERVATION.value
    GOAL_TRANSITION = WakeReason.GOAL_TRANSITION.value
    ENVIRONMENTAL_CHANGE = WakeReason.ENVIRONMENTAL_CHANGE.value
    SCHEDULED_REFLECTION = WakeReason.SCHEDULED_REFLECTION.value
    MAX_IDLE = WakeReason.MAX_IDLE.value
    SELF_UNAVAILABLE = WakeReason.SELF_UNAVAILABLE.value
    ROUTINE_DUE = "routine_due"
    ROUTINE_UNEXPECTED_RESULT = f"routine:{RoutineWakeCue.UNEXPECTED_RESULT.value}"
    ROUTINE_THREAT = f"routine:{RoutineWakeCue.THREAT.value}"
    ROUTINE_SOCIAL_INTERACTION = f"routine:{RoutineWakeCue.SOCIAL_INTERACTION.value}"
    ROUTINE_IMPORTANT_OBSERVATION = (
        f"routine:{RoutineWakeCue.IMPORTANT_OBSERVATION.value}"
    )
    ROUTINE_GOAL_TRANSITION = f"routine:{RoutineWakeCue.GOAL_TRANSITION.value}"
    ROUTINE_ENVIRONMENTAL_CHANGE = (
        f"routine:{RoutineWakeCue.ENVIRONMENTAL_CHANGE.value}"
    )


_REASON_ORDER: Final[dict[SchedulerReason, int]] = {
    reason: index for index, reason in enumerate(SchedulerReason)
}

_ROUTINE_CUE_REASONS: Final[dict[RoutineWakeCue, SchedulerReason]] = {
    cue: SchedulerReason(f"routine:{cue.value}") for cue in RoutineWakeCue
}


def routine_wake_reason(cue: RoutineWakeCue) -> SchedulerReason:
    """Map one owner-local routine cue to its prefixed scheduler reason."""

    if type(cue) is not RoutineWakeCue:
        raise TypeError("cue must be RoutineWakeCue")
    return _ROUTINE_CUE_REASONS[cue]


class SchedulerSerializationError(ValueError):
    """Fail-closed scheduler codec/validation error with stable metadata only."""

    def __init__(self, code: str, path: str) -> None:
        self.code = code
        self.path = path
        super().__init__(f"{code}:{path}")


def _require_exact_int(value: object, *, field: str) -> int:
    if type(value) is not int:
        raise TypeError(f"{field} must be an exact int")
    return value


def _require_observation_tick(value: object) -> int:
    tick = _require_exact_int(value, field="observation_tick")
    if tick < 0:
        raise ValueError("observation_tick must be non-negative (code=invalid_tick)")
    return tick


def _require_interval(value: object, *, field: str) -> int:
    interval = _require_exact_int(value, field=field)
    if not (
        MIN_HIERARCHICAL_SCHEDULER_INTERVAL_TICKS
        <= interval
        <= MAX_HIERARCHICAL_SCHEDULER_INTERVAL_TICKS
    ):
        raise ValueError(
            f"{field} must be in [1, {MAX_HIERARCHICAL_SCHEDULER_INTERVAL_TICKS}] "
            "(code=scheduler_interval_out_of_range)"
        )
    return interval


def observation_slot_due(observation_tick: int, interval_ticks: int) -> bool:
    """Return whether an absolute observation tick is a calendar slot.

    Slots close at the positive boundary ``observation_tick + 1``. The test is
    intentionally absolute so a fork or process restart never resets the
    cadence.
    """

    tick = _require_observation_tick(observation_tick)
    interval = _require_interval(interval_ticks, field="interval_ticks")
    return (tick + 1) % interval == 0


def analytics_boundary_due(boundary_tick: int, interval_ticks: int) -> bool:
    """Return whether a positive finalized boundary is a coarse analytics slot."""

    boundary = _require_exact_int(boundary_tick, field="boundary_tick")
    interval = _require_interval(interval_ticks, field="interval_ticks")
    if boundary <= 0:
        return False
    return boundary % interval == 0


@dataclass(frozen=True, slots=True)
class HierarchicalSchedulerSpec:
    """Closed opt-in cadence document carried by ``runner-config-v67``.

    Intervals are absolute tick periods with no implicit defaults in the wire
    document. The strict ordering keeps routine cognition denser than
    reflection, which stays denser than coarse analytics.
    """

    routine_interval_ticks: int
    reflection_interval_ticks: int
    analytics_interval_ticks: int
    schema_version: str = HIERARCHICAL_SCHEDULER_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not str:
            raise TypeError("HierarchicalSchedulerSpec.schema_version must be str")
        if self.schema_version != HIERARCHICAL_SCHEDULER_SCHEMA_VERSION:
            raise ValueError(
                f"unsupported hierarchical scheduler schema_version="
                f"{self.schema_version!r} "
                "(code=hierarchical_scheduler_schema_unsupported)"
            )
        routine = _require_interval(
            self.routine_interval_ticks, field="routine_interval_ticks"
        )
        reflection = _require_interval(
            self.reflection_interval_ticks, field="reflection_interval_ticks"
        )
        analytics = _require_interval(
            self.analytics_interval_ticks, field="analytics_interval_ticks"
        )
        if not routine < reflection < analytics:
            raise ValueError(
                "scheduler intervals must satisfy routine < reflection < analytics "
                "(code=scheduler_intervals_not_increasing)"
            )
        _LOG.debug(
            "hierarchical_scheduler_spec_built schema_version=%s "
            "routine_interval_ticks=%s reflection_interval_ticks=%s "
            "analytics_interval_ticks=%s",
            self.schema_version,
            routine,
            reflection,
            analytics,
        )

    def routine_slot_due(self, observation_tick: int) -> bool:
        return observation_slot_due(observation_tick, self.routine_interval_ticks)

    def reflection_slot_due(self, observation_tick: int) -> bool:
        return observation_slot_due(observation_tick, self.reflection_interval_ticks)

    def analytics_due(self, observation_tick: int) -> bool:
        tick = _require_observation_tick(observation_tick)
        return analytics_boundary_due(tick + 1, self.analytics_interval_ticks)

    def reflection_lod_eligible(
        self,
        observation_tick: int,
        directive: CognitiveFidelityDirective,
    ) -> bool:
        """Calendar opportunity intersected with the existing LOD gate.

        Native reflection mode is an owner strategy concern and is applied by
        the caller. A non-overlapping LOD pass never queues a deferred slot.
        """

        if type(directive) is not CognitiveFidelityDirective:
            raise TypeError("directive must be CognitiveFidelityDirective")
        return self.reflection_slot_due(observation_tick) and not (
            directive.reflection_suppressed
        )


@dataclass(frozen=True, slots=True)
class SchedulerOwnerDecision:
    """One screened owner's recorded scheduling decision."""

    owner_id: AgentId
    reasons: tuple[SchedulerReason, ...]
    dispatch: SchedulerDispatchClass
    reflection_allowed: bool

    def __post_init__(self) -> None:
        if type(self.owner_id) is not AgentId:
            raise TypeError("SchedulerOwnerDecision.owner_id must be AgentId")
        raw_reasons = self.reasons
        if isinstance(raw_reasons, (str, bytes)) or not isinstance(
            raw_reasons, Sequence
        ):
            raise TypeError("SchedulerOwnerDecision.reasons must be a sequence")
        reasons = tuple(raw_reasons)
        if any(type(reason) is not SchedulerReason for reason in reasons):
            raise TypeError(
                "SchedulerOwnerDecision.reasons must contain SchedulerReason values"
            )
        if len(set(reasons)) != len(reasons):
            raise ValueError(
                "SchedulerOwnerDecision.reasons must not repeat "
                "(code=scheduler_reason_duplicate)"
            )
        reasons = tuple(sorted(reasons, key=_REASON_ORDER.__getitem__))
        object.__setattr__(self, "reasons", reasons)
        if type(self.dispatch) is not SchedulerDispatchClass:
            raise TypeError(
                "SchedulerOwnerDecision.dispatch must be SchedulerDispatchClass"
            )
        if type(self.reflection_allowed) is not bool:
            raise TypeError("SchedulerOwnerDecision.reflection_allowed must be bool")
        if self.dispatch is SchedulerDispatchClass.IDLE:
            if reasons:
                raise ValueError(
                    "idle scheduler rows must not carry reasons "
                    "(code=scheduler_idle_reason)"
                )
            if self.reflection_allowed:
                raise ValueError(
                    "idle scheduler rows must not allow reflection "
                    "(code=scheduler_idle_reflection)"
                )
        elif self.dispatch is SchedulerDispatchClass.ROUTINE_SHORTCUT:
            if reasons != (SchedulerReason.ROUTINE_DUE,):
                raise ValueError(
                    "routine_shortcut rows require exactly routine_due "
                    "(code=scheduler_shortcut_reason)"
                )
            if self.reflection_allowed:
                raise ValueError(
                    "routine_shortcut rows must not allow reflection "
                    "(code=scheduler_shortcut_reflection)"
                )
        elif not reasons:
            raise ValueError(
                "ordinary scheduler rows require at least one reason "
                "(code=scheduler_ordinary_reason_missing)"
            )
        if (
            SchedulerReason.SCHEDULED_REFLECTION in reasons
            and not self.reflection_allowed
        ):
            raise ValueError(
                "scheduled_reflection requires reflection_allowed "
                "(code=scheduler_reflection_reason_not_allowed)"
            )


@dataclass(frozen=True, slots=True)
class SchedulerTickDecision:
    """Canonical scheduling receipt for one committed tick boundary."""

    tick: int
    schedule_sha256: str
    analytics_due: bool
    owners: tuple[SchedulerOwnerDecision, ...]
    schema_version: str = SCHEDULER_TICK_DECISION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not str:
            raise TypeError("SchedulerTickDecision.schema_version must be str")
        if self.schema_version != SCHEDULER_TICK_DECISION_SCHEMA_VERSION:
            raise ValueError(
                f"unsupported scheduler decision schema_version="
                f"{self.schema_version!r} "
                "(code=scheduler_decision_schema_unsupported)"
            )
        object.__setattr__(self, "tick", _require_observation_tick(self.tick))
        if type(self.schedule_sha256) is not str:
            raise TypeError("SchedulerTickDecision.schedule_sha256 must be str")
        if _SHA256_PATTERN.fullmatch(self.schedule_sha256) is None:
            raise ValueError(
                "SchedulerTickDecision.schedule_sha256 must be lowercase sha256 "
                "(code=scheduler_digest_invalid)"
            )
        if type(self.analytics_due) is not bool:
            raise TypeError("SchedulerTickDecision.analytics_due must be bool")
        raw_owners = self.owners
        if isinstance(raw_owners, (str, bytes)) or not isinstance(raw_owners, Sequence):
            raise TypeError("SchedulerTickDecision.owners must be a sequence")
        owners = tuple(raw_owners)
        if len(owners) > MAX_SCHEDULER_DECISION_ROWS:
            raise ValueError(
                f"owners exceeds {MAX_SCHEDULER_DECISION_ROWS} rows "
                "(code=scheduler_decision_too_many_rows)"
            )
        if any(type(row) is not SchedulerOwnerDecision for row in owners):
            raise TypeError(
                "SchedulerTickDecision.owners must contain SchedulerOwnerDecision "
                "values"
            )
        owner_ids = [row.owner_id.value for row in owners]
        if len(set(owner_ids)) != len(owner_ids):
            raise ValueError(
                "SchedulerTickDecision.owners must have unique owners "
                "(code=scheduler_owner_duplicate)"
            )
        object.__setattr__(
            self,
            "owners",
            tuple(sorted(owners, key=lambda row: row.owner_id.value)),
        )
        _LOG.debug(
            "scheduler_tick_decision_built tick=%s rows=%s analytics_due=%s",
            self.tick,
            len(owners),
            self.analytics_due,
        )


def validate_scheduler_tick_decision(
    decision: SchedulerTickDecision,
    spec: HierarchicalSchedulerSpec,
    *,
    expected_schedule_sha256: str,
) -> None:
    """Validate recorded facts against the configured calendar.

    Only recorded fields are checked. Native trigger inputs are never
    re-evaluated, so a replayed decision cannot manufacture a wake it did not
    record.
    """

    if type(decision) is not SchedulerTickDecision:
        raise TypeError("decision must be SchedulerTickDecision")
    if type(spec) is not HierarchicalSchedulerSpec:
        raise TypeError("spec must be HierarchicalSchedulerSpec")
    if type(expected_schedule_sha256) is not str:
        raise TypeError("expected_schedule_sha256 must be str")
    if decision.schedule_sha256 != expected_schedule_sha256:
        raise SchedulerSerializationError(
            "scheduler_digest_mismatch", "$.schedule_sha256"
        )
    if decision.analytics_due != spec.analytics_due(decision.tick):
        raise SchedulerSerializationError(
            "scheduler_analytics_flag_mismatch", "$.analytics_due"
        )
    routine_slot = spec.routine_slot_due(decision.tick)
    reflection_slot = spec.reflection_slot_due(decision.tick)
    for index, row in enumerate(decision.owners):
        path = f"$.owners[{index}]"
        has_routine_due = SchedulerReason.ROUTINE_DUE in row.reasons
        if has_routine_due != routine_slot:
            raise SchedulerSerializationError(
                "scheduler_routine_slot_mismatch", f"{path}.reasons"
            )
        has_reflection = SchedulerReason.SCHEDULED_REFLECTION in row.reasons
        if not reflection_slot and (has_reflection or row.reflection_allowed):
            raise SchedulerSerializationError("scheduler_reflection_off_slot", path)
    _LOG.debug(
        "scheduler_tick_decision_validated tick=%s rows=%s routine_slot=%s "
        "reflection_slot=%s analytics_due=%s",
        decision.tick,
        len(decision.owners),
        routine_slot,
        reflection_slot,
        decision.analytics_due,
    )


def validate_scheduler_tick_decision_for_config(
    decision: SchedulerTickDecision,
    config: SimulationRunnerConfig,
) -> None:
    """Validate a decision against one decoded runner configuration."""

    # Late import keeps the receipt module independent of runner serialization.
    from simulation.runner_serialization import scheduler_schedule_fingerprint

    spec = getattr(config, "hierarchical_scheduler", None)
    if type(spec) is not HierarchicalSchedulerSpec:
        raise SchedulerSerializationError(
            "hierarchical_scheduler_missing", "$.hierarchical_scheduler"
        )
    validate_scheduler_tick_decision(
        decision,
        spec,
        expected_schedule_sha256=scheduler_schedule_fingerprint(config),
    )


def _canonical_dumps(value: object) -> bytes:
    text = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return text.encode("utf-8")


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise SchedulerSerializationError("duplicate_key", "$")
        result[key] = value
    return result


def _reject_constant(value: str) -> object:
    raise SchedulerSerializationError("invalid_json", "$")


def _require_keys(data: Mapping[str, object], required: set[str], *, path: str) -> None:
    keys = set(data)
    if required - keys:
        raise SchedulerSerializationError("missing_field", path)
    if keys - required:
        raise SchedulerSerializationError("invalid_fields", path)


def scheduler_tick_decision_document(
    decision: SchedulerTickDecision,
) -> dict[str, object]:
    """Structured canonical document used by the journal tag."""

    if type(decision) is not SchedulerTickDecision:
        raise TypeError(
            "scheduler_tick_decision_document requires SchedulerTickDecision"
        )
    return {
        "schema_version": decision.schema_version,
        "tick": decision.tick,
        "schedule_sha256": decision.schedule_sha256,
        "analytics_due": decision.analytics_due,
        "owners": [
            {
                "owner_id": row.owner_id.value,
                "reasons": [reason.value for reason in row.reasons],
                "dispatch": row.dispatch.value,
                "reflection_allowed": row.reflection_allowed,
            }
            for row in decision.owners
        ],
    }


def scheduler_tick_decision_from_document(
    data: object,
) -> SchedulerTickDecision:
    """Decode a structured canonical document back into a verified decision."""

    if not isinstance(data, Mapping):
        raise SchedulerSerializationError("invalid_object", "$")
    try:
        payload = _canonical_dumps(dict(data))
    except (TypeError, ValueError, RecursionError) as exc:
        raise SchedulerSerializationError("invalid_json", "$") from exc
    return decode_scheduler_tick_decision(payload)


def encode_scheduler_tick_decision(decision: SchedulerTickDecision) -> bytes:
    """Encode one decision as strict canonical UTF-8 JSON bytes."""

    if type(decision) is not SchedulerTickDecision:
        raise TypeError("encode_scheduler_tick_decision requires SchedulerTickDecision")
    payload = _canonical_dumps(scheduler_tick_decision_document(decision))
    if len(payload) > MAX_SCHEDULER_DECISION_BYTES:
        raise SchedulerSerializationError("decision_too_large", "$")
    return payload


def scheduler_tick_decision_sha256(decision: SchedulerTickDecision) -> str:
    """Stable content digest used to bind a receipt to its journal commit."""

    return hashlib.sha256(encode_scheduler_tick_decision(decision)).hexdigest()


def _decode_owner_row(data: object, *, path: str) -> SchedulerOwnerDecision:
    if not isinstance(data, dict):
        raise SchedulerSerializationError("invalid_object", path)
    _require_keys(
        data,
        {"owner_id", "reasons", "dispatch", "reflection_allowed"},
        path=path,
    )
    owner_raw = data["owner_id"]
    if not isinstance(owner_raw, str):
        raise SchedulerSerializationError("invalid_string", f"{path}.owner_id")
    try:
        owner_id = AgentId(owner_raw)
    except (TypeError, ValueError) as exc:
        raise SchedulerSerializationError("invalid_model", f"{path}.owner_id") from exc
    reasons_raw = data["reasons"]
    if not isinstance(reasons_raw, list):
        raise SchedulerSerializationError("invalid_array", f"{path}.reasons")
    reasons: list[SchedulerReason] = []
    for index, raw_reason in enumerate(reasons_raw):
        if not isinstance(raw_reason, str):
            raise SchedulerSerializationError(
                "invalid_string", f"{path}.reasons[{index}]"
            )
        try:
            reasons.append(SchedulerReason(raw_reason))
        except ValueError as exc:
            raise SchedulerSerializationError(
                "invalid_model", f"{path}.reasons[{index}]"
            ) from exc
    dispatch_raw = data["dispatch"]
    if not isinstance(dispatch_raw, str):
        raise SchedulerSerializationError("invalid_string", f"{path}.dispatch")
    try:
        dispatch = SchedulerDispatchClass(dispatch_raw)
    except ValueError as exc:
        raise SchedulerSerializationError("invalid_model", f"{path}.dispatch") from exc
    reflection_raw = data["reflection_allowed"]
    if type(reflection_raw) is not bool:
        raise SchedulerSerializationError("invalid_bool", f"{path}.reflection_allowed")
    try:
        return SchedulerOwnerDecision(
            owner_id=owner_id,
            reasons=tuple(reasons),
            dispatch=dispatch,
            reflection_allowed=reflection_raw,
        )
    except (TypeError, ValueError) as exc:
        raise SchedulerSerializationError("invalid_model", path) from exc


def _decode_nonneg_int(data: Mapping[str, object], key: str, *, path: str) -> int:
    value = data[key]
    if type(value) is not int or value < 0:
        raise SchedulerSerializationError("invalid_int", f"{path}.{key}")
    return value


def decode_scheduler_tick_decision(payload: bytes) -> SchedulerTickDecision:
    """Decode and byte-verify one canonical scheduler decision receipt."""

    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("decode_scheduler_tick_decision requires bytes")
    raw = bytes(payload)
    if len(raw) > MAX_SCHEDULER_DECISION_BYTES:
        raise SchedulerSerializationError("decision_too_large", "$")
    try:
        decoder = json.JSONDecoder(
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_constant,
        )
        data = decoder.decode(raw.decode("utf-8"))
    except SchedulerSerializationError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise SchedulerSerializationError("invalid_json", "$") from exc
    if not isinstance(data, dict):
        raise SchedulerSerializationError("invalid_object", "$")
    _require_keys(
        data,
        {"schema_version", "tick", "schedule_sha256", "analytics_due", "owners"},
        path="$",
    )
    schema_version = data["schema_version"]
    if not isinstance(schema_version, str):
        raise SchedulerSerializationError("invalid_string", "$.schema_version")
    digest = data["schedule_sha256"]
    if not isinstance(digest, str):
        raise SchedulerSerializationError("invalid_string", "$.schedule_sha256")
    analytics_due = data["analytics_due"]
    if type(analytics_due) is not bool:
        raise SchedulerSerializationError("invalid_bool", "$.analytics_due")
    owners_raw = data["owners"]
    if not isinstance(owners_raw, list):
        raise SchedulerSerializationError("invalid_array", "$.owners")
    if len(owners_raw) > MAX_SCHEDULER_DECISION_ROWS:
        raise SchedulerSerializationError("decision_too_many_rows", "$.owners")
    owners = tuple(
        _decode_owner_row(item, path=f"$.owners[{index}]")
        for index, item in enumerate(owners_raw)
    )
    try:
        decision = SchedulerTickDecision(
            tick=_decode_nonneg_int(data, "tick", path="$"),
            schedule_sha256=digest,
            analytics_due=analytics_due,
            owners=owners,
            schema_version=schema_version,
        )
    except (TypeError, ValueError) as exc:
        raise SchedulerSerializationError("invalid_model", "$") from exc
    canonical = encode_scheduler_tick_decision(decision)
    if canonical != raw:
        raise SchedulerSerializationError("noncanonical_encoding", "$")
    return decision
