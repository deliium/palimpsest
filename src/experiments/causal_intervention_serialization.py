"""Canonical retained evidence for V4-65 prefix and branch artifacts."""

from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Mapping
from typing import Final, cast

from experiments.causal_intervention_design import CausalRosterRow
from experiments.causal_intervention_report import (
    CausalEndpointValue,
    decode_terminal_evidence,
    encode_terminal_evidence,
)
from experiments.causal_intervention_runner import (
    CausalBranchExecution,
    CausalPrefixExecution,
)
from simulation.causal_interventions import (
    decode_causal_boundary,
)
from simulation.journal import decode_persistence, encode_persistence
from simulation.persistence import WorldEvent
from world.events import WorldEvent as _WorldEvent

__all__ = [
    "branch_evidence_digest",
    "decode_branch_artifact",
    "decode_prefix_artifact",
    "encode_branch_artifact",
    "encode_prefix_artifact",
]

_MAX_EVENT_BYTES: Final[int] = 256 * 1024


def _b64(payload: bytes) -> str:
    return base64.b64encode(payload).decode("ascii")


def _unb64(value: object, *, maximum: int) -> bytes:
    if type(value) is not str:
        raise ValueError("invalid_base64")
    try:
        payload = base64.b64decode(value.encode("ascii"), validate=True)
    except (ValueError, UnicodeEncodeError) as exc:
        raise ValueError("invalid_base64") from exc
    if len(payload) > maximum:
        raise ValueError("artifact_too_large")
    return payload


def encode_branch_artifact(branch: CausalBranchExecution) -> dict[str, object]:
    events: list[dict[str, object]] = []
    for event in branch.events:
        encoded = encode_persistence(event)
        events.append({"payload": _b64(encoded)})
    return {
        "row": branch.row.to_document(),
        "status": branch.status,
        "reason_code": branch.reason_code,
        "boundary": (
            None if branch.boundary is None else branch.boundary.to_document()
        ),
        "endpoint": (
            None if branch.endpoint is None else branch.endpoint.to_document()
        ),
        "terminal": (
            None
            if branch.terminal is None
            else encode_terminal_evidence(branch.terminal)
        ),
        "events": events,
        "base_snapshot": _b64(branch.base_snapshot_bytes),
        "events_digest": hashlib.sha256(
            json.dumps(events, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
    }


def decode_branch_artifact(document: Mapping[str, object]) -> CausalBranchExecution:
    row_value = document["row"]
    if type(row_value) is not dict:
        raise ValueError("invalid_branch_row")
    row = CausalRosterRow(
        assignment_id=str(row_value["assignment_id"]),
        arm_id=str(row_value["arm_id"]),
        role=str(row_value["role"]),
        seed=int(row_value["seed"]),
        stochastic_identity=str(row_value["stochastic_identity"]),
        parent_run_id=str(row_value["parent_run_id"]),
        child_run_id=str(row_value["child_run_id"]),
        config_fingerprint=str(row_value["config_fingerprint"]),
    )
    boundary_value = document["boundary"]
    boundary = (
        None
        if boundary_value is None
        else decode_causal_boundary(boundary_value)  # type: ignore[arg-type]
    )
    endpoint_value = document["endpoint"]
    endpoint = None
    if endpoint_value is not None:
        if type(endpoint_value) is not dict:
            raise ValueError("invalid_endpoint")
        endpoint = CausalEndpointValue(
            endpoint_id=str(endpoint_value["endpoint_id"]),
            method=str(endpoint_value["method"]),
            value=(
                None
                if endpoint_value["value"] is None
                else float(endpoint_value["value"])
            ),
            coverage=str(endpoint_value["coverage"]),
            reason_code=(
                None
                if endpoint_value["reason_code"] is None
                else str(endpoint_value["reason_code"])
            ),
        )
    terminal_value = document["terminal"]
    terminal = (
        None
        if terminal_value is None
        else decode_terminal_evidence(terminal_value)  # type: ignore[arg-type]
    )
    events_value = document["events"]
    if type(events_value) is not list:
        raise ValueError("invalid_branch_events")
    events: list[_WorldEvent] = []
    for raw in events_value:
        if type(raw) is not dict:
            raise ValueError("invalid_branch_event")
        payload = _unb64(raw["payload"], maximum=_MAX_EVENT_BYTES)
        decoded = decode_persistence(payload, WorldEvent)
        if type(decoded) is not _WorldEvent:
            raise ValueError("invalid_branch_event")
        events.append(decoded)
    return CausalBranchExecution(
        row=row,
        status=str(document["status"]),
        reason_code=(
            None if document["reason_code"] is None else str(document["reason_code"])
        ),
        boundary=boundary,
        endpoint=endpoint,
        events=tuple(events),
        terminal=terminal,
        base_snapshot_bytes=_unb64(
            document.get("base_snapshot", ""), maximum=16 * 1024 * 1024
        ),
    )


def branch_evidence_digest(branch: CausalBranchExecution) -> str:
    document = encode_branch_artifact(branch)
    return hashlib.sha256(
        json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def encode_prefix_artifact(prefix: CausalPrefixExecution) -> dict[str, object]:
    return {
        "seed": prefix.seed,
        "parent_run_id": prefix.parent_run_id,
        "fork_tick": prefix.fork_tick,
        "horizon": prefix.horizon,
        "prefix_objective_digest": prefix.prefix_objective_digest,
        "checkpoint_digest": prefix.checkpoint_digest,
        "targets": dict(prefix.targets),
        "parent_unchanged": prefix.parent_unchanged,
        "snapshot": _b64(prefix.snapshot_bytes),
        "bootstrap": _b64(prefix.bootstrap_bytes),
        "branches": [
            encode_branch_artifact(branch) for branch in prefix.branches
        ],
    }


def decode_prefix_artifact(
    document: Mapping[str, object],
) -> CausalPrefixExecution:
    targets_value = document["targets"]
    if type(targets_value) is not dict:
        raise ValueError("invalid_prefix_targets")
    branches_value = document["branches"]
    if type(branches_value) is not list:
        raise ValueError("invalid_prefix_branches")
    branches: list[CausalBranchExecution] = []
    for raw in branches_value:
        if type(raw) is not dict:
            raise ValueError("invalid_prefix_branch")
        branches.append(decode_branch_artifact(raw))
    return CausalPrefixExecution(
        seed=int(cast(int, document["seed"])),
        parent_run_id=str(document["parent_run_id"]),
        fork_tick=int(cast(int, document["fork_tick"])),
        horizon=int(cast(int, document["horizon"])),
        prefix_objective_digest=str(document["prefix_objective_digest"]),
        checkpoint_digest=str(document["checkpoint_digest"]),
        targets={str(key): str(value) for key, value in targets_value.items()},
        parent_unchanged=bool(document["parent_unchanged"]),
        branches=tuple(branches),
        snapshot_bytes=_unb64(
            document["snapshot"], maximum=16 * 1024 * 1024
        ),
        bootstrap_bytes=_unb64(
            document["bootstrap"], maximum=16 * 1024 * 1024
        ),
    )
