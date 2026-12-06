"""Typed researcher boundary interventions for matched causal experiments.

A V4-65 intervention is not an in-world action, testimony, or event. It is a
single exogenous change applied by the trusted simulation authority to one
freshly restored child world at a verified fork boundary ``F``. The parent
prefix stays immutable; a child retains an ordinary native objective base plus
its own suffix.

The payloads here are trusted research metadata. They are deliberately
separate from ``simulation.branching.ResearchIntervention`` (the legacy
API/control-plane fork protocol): no command decoder, API route, observer
semantic, or agent-facing contract accepts these kinds.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final

from world.identifiers import require_stable_id

__all__ = [
    "CAUSAL_BOUNDARY_SCHEMA",
    "CAUSAL_INTERVENTION_REASON_CODES",
    "CausalInterventionBoundary",
    "CausalInterventionError",
    "InterventionApplicationStatus",
    "InterventionKind",
    "InterventionPayload",
    "boundary_to_document",
    "canonical_payload_document",
    "decode_causal_boundary",
    "payload_fingerprint",
    "validate_payload",
]

_LOG: Final[logging.Logger] = logging.getLogger("simulation.causal_interventions")

CAUSAL_BOUNDARY_SCHEMA: Final[str] = "causal-intervention-boundary-v1"

CAUSAL_INTERVENTION_REASON_CODES: Final[frozenset[str]] = frozenset(
    {
        "channel_inactive",
        "target_missing",
        "target_destroyed",
        "target_already_dead",
        "target_not_settled",
        "target_has_dependents",
        "record_precondition_mismatch",
        "technology_anchor_unverified",
        "invalid_membership_fixture",
        "no_effect",
        "route_not_open",
        "route_in_use",
        "disease_present",
        "infrastructure_missing",
        "invalid_payload",
        "wrong_stage",
        "boundary_mismatch",
        "second_application",
        "prefix_replay_mismatch",
        "fork_state_mismatch",
        "prefix_unfinalized",
        "fork_provider_unsupported",
        "unmatched_random_channel",
    }
)

_MAX_MARK_BYTES: Final[int] = 4096
_MAX_MARKS: Final[int] = 16
_SHA256_LEN: Final[int] = 64


class CausalInterventionError(ValueError):
    """Fail-closed V4-65 validation or boundary error with a stable code."""

    def __init__(self, code: str, path: str = "$") -> None:
        if not isinstance(code, str) or not code:
            raise TypeError("CausalInterventionError.code must be a non-empty str")
        self.code = code
        self.path = path
        super().__init__(code)


def _fail(code: str, path: str = "$") -> CausalInterventionError:
    return CausalInterventionError(code, path)


class InterventionKind(StrEnum):
    """Closed V4-65 treatment catalog (one payload per treatment arm)."""

    CONTROL = "control"
    DESTROY_ARCHIVE = "destroy_archive"
    REMOVE_MEDIATOR = "remove_mediator"
    CLOSE_ROUTE = "close_route"
    INTRODUCE_DISEASE = "introduce_disease"
    REPLACE_RECORD_MARKS = "replace_record_marks"
    REMOVE_INFRASTRUCTURE = "remove_infrastructure"
    ALTER_INSTITUTION_MEMBERSHIP = "alter_institution_membership"
    TECHNOLOGY_SOURCE = "technology_source"


class InterventionApplicationStatus(StrEnum):
    """Outcome of one boundary application against the sealed child base."""

    APPLIED = "applied"
    NO_EFFECT = "no_effect"
    REJECTED = "rejected"
    INELIGIBLE = "ineligible"


def _require_text(value: object, path: str, *, maximum: int = 128) -> str:
    if type(value) is not str:
        raise _fail("invalid_payload", path)
    try:
        return require_stable_id(path, value)
    except ValueError as exc:
        raise _fail("invalid_payload", path) from exc


def _require_sha256(value: object, path: str) -> str:
    if type(value) is not str or len(value) != _SHA256_LEN:
        raise _fail("invalid_payload", path)
    if any(char not in "0123456789abcdef" for char in value):
        raise _fail("invalid_payload", path)
    return value


@dataclass(frozen=True, slots=True)
class InterventionPayload:
    """One closed exogenous change; ``control`` carries no target."""

    kind: InterventionKind
    repository_id: str | None = None
    agent_id: str | None = None
    origin_id: str | None = None
    destination_id: str | None = None
    artifact_id: str | None = None
    expected_marks_sha256: str | None = None
    replacement_marks: tuple[str, ...] = ()
    asset_id: str | None = None
    operation: str | None = None
    mode: str | None = None

    def __post_init__(self) -> None:
        validate_payload(self)


_PAYLOAD_FIELDS: Final[tuple[str, ...]] = (
    "repository_id",
    "agent_id",
    "origin_id",
    "destination_id",
    "artifact_id",
    "expected_marks_sha256",
    "replacement_marks",
    "asset_id",
    "operation",
    "mode",
)


def _present_fields(payload: InterventionPayload) -> dict[str, bool]:
    present = {
        "repository_id": payload.repository_id is not None,
        "agent_id": payload.agent_id is not None,
        "origin_id": payload.origin_id is not None,
        "destination_id": payload.destination_id is not None,
        "artifact_id": payload.artifact_id is not None,
        "expected_marks_sha256": payload.expected_marks_sha256 is not None,
        "replacement_marks": bool(payload.replacement_marks),
        "asset_id": payload.asset_id is not None,
        "operation": payload.operation is not None,
        "mode": payload.mode is not None,
    }
    return present


def _assert_only_fields(
    payload: InterventionPayload, *, allowed: frozenset[str]
) -> None:
    present = _present_fields(payload)
    for field_name, is_set in present.items():
        if is_set and field_name not in allowed:
            raise _fail("invalid_payload", f"$.{field_name}")


def validate_payload(payload: InterventionPayload) -> InterventionPayload:
    """Validate the exact field set and value shape for one kind."""
    if type(payload) is not InterventionPayload:
        raise _fail("invalid_payload")
    if type(payload.kind) is not InterventionKind:
        raise _fail("invalid_payload", "$.kind")
    kind = payload.kind
    if kind is InterventionKind.CONTROL:
        _assert_only_fields(payload, allowed=frozenset())
        return payload
    if kind is InterventionKind.DESTROY_ARCHIVE:
        _assert_only_fields(payload, allowed=frozenset({"repository_id"}))
        _require_text(payload.repository_id, "$.repository_id")
    elif kind is InterventionKind.REMOVE_MEDIATOR:
        _assert_only_fields(payload, allowed=frozenset({"agent_id"}))
        _require_text(payload.agent_id, "$.agent_id")
    elif kind is InterventionKind.CLOSE_ROUTE:
        _assert_only_fields(
            payload, allowed=frozenset({"origin_id", "destination_id"})
        )
        origin = _require_text(payload.origin_id, "$.origin_id")
        destination = _require_text(payload.destination_id, "$.destination_id")
        if origin == destination:
            raise _fail("invalid_payload", "$.destination_id")
    elif kind is InterventionKind.INTRODUCE_DISEASE:
        _assert_only_fields(payload, allowed=frozenset({"agent_id"}))
        _require_text(payload.agent_id, "$.agent_id")
    elif kind is InterventionKind.REPLACE_RECORD_MARKS:
        _assert_only_fields(
            payload,
            allowed=frozenset(
                {"artifact_id", "expected_marks_sha256", "replacement_marks"}
            ),
        )
        _require_text(payload.artifact_id, "$.artifact_id")
        _require_sha256(payload.expected_marks_sha256, "$.expected_marks_sha256")
        _validate_marks(payload.replacement_marks)
    elif kind is InterventionKind.REMOVE_INFRASTRUCTURE:
        _assert_only_fields(payload, allowed=frozenset({"asset_id"}))
        _require_text(payload.asset_id, "$.asset_id")
    elif kind is InterventionKind.ALTER_INSTITUTION_MEMBERSHIP:
        _assert_only_fields(
            payload,
            allowed=frozenset({"repository_id", "agent_id", "operation"}),
        )
        _require_text(payload.repository_id, "$.repository_id")
        _require_text(payload.agent_id, "$.agent_id")
        if payload.operation not in {"add", "remove"}:
            raise _fail("invalid_payload", "$.operation")
    elif kind is InterventionKind.TECHNOLOGY_SOURCE:
        _assert_only_fields(payload, allowed=frozenset({"artifact_id", "mode"}))
        _require_text(payload.artifact_id, "$.artifact_id")
        if payload.mode not in {"preserve", "destroy"}:
            raise _fail("invalid_payload", "$.mode")
    else:
        raise _fail("invalid_payload", "$.kind")
    return payload


def _validate_marks(marks: object) -> None:
    if isinstance(marks, (str, bytes)) or not isinstance(marks, Sequence):
        raise _fail("invalid_payload", "$.replacement_marks")
    values = tuple(marks)
    if not values or len(values) > _MAX_MARKS:
        raise _fail("invalid_payload", "$.replacement_marks")
    total = 0
    for index, value in enumerate(values):
        if type(value) is not str:
            raise _fail("invalid_payload", f"$.replacement_marks[{index}]")
        total += len(value.encode("utf-8"))
        if total > _MAX_MARK_BYTES:
            raise _fail("invalid_payload", "$.replacement_marks")


def _payload_document(payload: InterventionPayload) -> dict[str, object]:
    kind = payload.kind
    document: dict[str, object] = {"kind": kind.value}
    if kind is InterventionKind.DESTROY_ARCHIVE:
        document["repository_id"] = payload.repository_id
    elif kind in (
        InterventionKind.REMOVE_MEDIATOR,
        InterventionKind.INTRODUCE_DISEASE,
    ):
        document["agent_id"] = payload.agent_id
    elif kind is InterventionKind.CLOSE_ROUTE:
        document["origin_id"] = payload.origin_id
        document["destination_id"] = payload.destination_id
    elif kind is InterventionKind.REPLACE_RECORD_MARKS:
        document["artifact_id"] = payload.artifact_id
        document["expected_marks_sha256"] = payload.expected_marks_sha256
        document["replacement_marks"] = list(payload.replacement_marks)
    elif kind is InterventionKind.REMOVE_INFRASTRUCTURE:
        document["asset_id"] = payload.asset_id
    elif kind is InterventionKind.ALTER_INSTITUTION_MEMBERSHIP:
        document["repository_id"] = payload.repository_id
        document["agent_id"] = payload.agent_id
        document["operation"] = payload.operation
    elif kind is InterventionKind.TECHNOLOGY_SOURCE:
        document["artifact_id"] = payload.artifact_id
        document["mode"] = payload.mode
    return document


def canonical_payload_document(payload: InterventionPayload) -> dict[str, object]:
    """Exact key-set canonical document for one validated payload."""
    validate_payload(payload)
    return _payload_document(payload)


def payload_fingerprint(payload: InterventionPayload) -> str:
    """Stable SHA-256 hex over the canonical payload document."""
    document = canonical_payload_document(payload)
    encoded = json.dumps(
        document, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class CausalInterventionBoundary:
    """Replay-verifiable receipt for one child's only exogenous change."""

    schema: str
    parent_run_id: str
    child_run_id: str
    arm_id: str
    seed: int
    fork_tick: int
    revision: int
    source_prefix_digest: str
    checkpoint_digest: str
    intervention_fingerprint: str
    child_pre_boundary_digest: str
    child_post_boundary_digest: str
    parent_config_fingerprint: str
    child_config_fingerprint: str
    status: InterventionApplicationStatus
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if self.schema != CAUSAL_BOUNDARY_SCHEMA:
            raise _fail("invalid_payload", "$.schema")
        _require_text(self.parent_run_id, "$.parent_run_id")
        _require_text(self.child_run_id, "$.child_run_id")
        _require_text(self.arm_id, "$.arm_id")
        for name, value in (
            ("seed", self.seed),
            ("fork_tick", self.fork_tick),
            ("revision", self.revision),
        ):
            if isinstance(value, bool) or type(value) is not int or value < 0:
                raise _fail("invalid_payload", f"$.{name}")
        for digest_name, digest_value in (
            ("source_prefix_digest", self.source_prefix_digest),
            ("checkpoint_digest", self.checkpoint_digest),
            ("intervention_fingerprint", self.intervention_fingerprint),
            ("child_pre_boundary_digest", self.child_pre_boundary_digest),
            ("child_post_boundary_digest", self.child_post_boundary_digest),
            ("parent_config_fingerprint", self.parent_config_fingerprint),
            ("child_config_fingerprint", self.child_config_fingerprint),
        ):
            _require_sha256(digest_value, f"$.{digest_name}")
        if type(self.status) is not InterventionApplicationStatus:
            raise _fail("invalid_payload", "$.status")
        if self.reason_code is not None:
            if self.reason_code not in CAUSAL_INTERVENTION_REASON_CODES:
                raise _fail("invalid_payload", "$.reason_code")

    def to_document(self) -> dict[str, object]:
        return boundary_to_document(self)


def boundary_to_document(
    boundary: CausalInterventionBoundary,
) -> dict[str, object]:
    if type(boundary) is not CausalInterventionBoundary:
        raise TypeError("boundary must be CausalInterventionBoundary")
    return {
        "schema": boundary.schema,
        "parent_run_id": boundary.parent_run_id,
        "child_run_id": boundary.child_run_id,
        "arm_id": boundary.arm_id,
        "seed": boundary.seed,
        "fork_tick": boundary.fork_tick,
        "revision": boundary.revision,
        "source_prefix_digest": boundary.source_prefix_digest,
        "checkpoint_digest": boundary.checkpoint_digest,
        "intervention_fingerprint": boundary.intervention_fingerprint,
        "child_pre_boundary_digest": boundary.child_pre_boundary_digest,
        "child_post_boundary_digest": boundary.child_post_boundary_digest,
        "parent_config_fingerprint": boundary.parent_config_fingerprint,
        "child_config_fingerprint": boundary.child_config_fingerprint,
        "status": boundary.status.value,
        "reason_code": boundary.reason_code,
    }


_BOUNDARY_KEYS: Final[frozenset[str]] = frozenset(
    {
        "schema",
        "parent_run_id",
        "child_run_id",
        "arm_id",
        "seed",
        "fork_tick",
        "revision",
        "source_prefix_digest",
        "checkpoint_digest",
        "intervention_fingerprint",
        "child_pre_boundary_digest",
        "child_post_boundary_digest",
        "parent_config_fingerprint",
        "child_config_fingerprint",
        "status",
        "reason_code",
    }
)


def decode_causal_boundary(document: Mapping[str, Any]) -> CausalInterventionBoundary:
    """Strict read of a retained boundary receipt."""
    if not isinstance(document, Mapping):
        raise TypeError("boundary document must be a mapping")
    if frozenset(document.keys()) != _BOUNDARY_KEYS:
        raise _fail("invalid_payload", "$")
    return CausalInterventionBoundary(
        schema=str(document["schema"]),
        parent_run_id=str(document["parent_run_id"]),
        child_run_id=str(document["child_run_id"]),
        arm_id=str(document["arm_id"]),
        seed=int(document["seed"]),
        fork_tick=int(document["fork_tick"]),
        revision=int(document["revision"]),
        source_prefix_digest=str(document["source_prefix_digest"]),
        checkpoint_digest=str(document["checkpoint_digest"]),
        intervention_fingerprint=str(document["intervention_fingerprint"]),
        child_pre_boundary_digest=str(document["child_pre_boundary_digest"]),
        child_post_boundary_digest=str(document["child_post_boundary_digest"]),
        parent_config_fingerprint=str(document["parent_config_fingerprint"]),
        child_config_fingerprint=str(document["child_config_fingerprint"]),
        status=InterventionApplicationStatus(str(document["status"])),
        reason_code=(
            None
            if document["reason_code"] is None
            else str(document["reason_code"])
        ),
    )
