"""Payload-free exact scientific fingerprints for population attempts."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from enum import Enum
from hashlib import sha256
from typing import Any

from simulation.runner_serialization import (
    build_runner_result_document,
    encode_runner_result_document,
    objective_projection_hash,
)
from simulation.serialization import encode_domain


def canonical_json(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _typed_value(value: object) -> object:
    """Encode native detached DTOs for which no public wire codec is provided."""
    if isinstance(value, Enum):
        return ["enum", type(value).__qualname__, _typed_value(value.value)]
    if value is None or type(value) in (bool, int, float, str):
        return value
    if isinstance(value, bytes):
        return ["bytes", value.hex()]
    if isinstance(value, (date, datetime)):
        return ["time", value.isoformat()]
    if is_dataclass(value):
        return [
            "value",
            type(value).__qualname__,
            [
                [item.name, _typed_value(getattr(value, item.name))]
                for item in fields(value)
            ],
        ]
    if isinstance(value, Mapping):
        pairs = [[_typed_value(key), _typed_value(item)] for key, item in value.items()]
        return ["mapping", sorted(pairs, key=lambda pair: canonical_json(pair[0]))]
    if isinstance(value, (tuple, list)):
        return [type(value).__name__, [_typed_value(item) for item in value]]
    if isinstance(value, (set, frozenset)):
        return [
            "set",
            sorted((_typed_value(item) for item in value), key=canonical_json),
        ]
    raise TypeError(f"unsupported_population_oracle_type:{type(value).__qualname__}")


def detached_digest(value: object) -> str:
    return digest(canonical_json(_typed_value(value)))


async def fingerprint_population_outcome(
    runner: Any, result: object, ticks: list[dict[str, object]]
) -> dict[str, object]:
    checkpoint = runner.export_runtime_checkpoint()
    research = await runner.export_finalized_research_boundary()
    expected = {reg.agent_id for reg in runner.engine.ordered_registrations}
    if (
        {row.owner_id for row in research.owners} != expected
        or {row.agent_id for row in checkpoint.runtime_states} != expected
        or checkpoint.pending_count
        or checkpoint.ticks_committed != len(ticks)
    ):
        raise ValueError("population_owner_export_incomplete")
    document = build_runner_result_document(result=result, config=runner.config)
    encoded = encode_runner_result_document(document)
    events = runner.engine.export_events().events
    return {
        "ticks": digest(canonical_json(ticks)),
        "result": digest(encoded),
        # Only this reference is backend-specific for the core/durable smoke.
        "backend_neutral_result": digest(
            canonical_json(
                {
                    key: value
                    for key, value in json.loads(encoded).items()
                    if key != "config_fingerprint"
                }
            )
        ),
        "projection": objective_projection_hash(runner.final_objective_projection()),
        "objective_facts": detached_digest(runner.engine.detached_objective_facts()),
        "checkpoint": detached_digest(checkpoint),
        "research_owners": detached_digest(
            tuple(detached_digest(row) for row in research.owners)
        ),
        "events": digest(
            canonical_json([digest(encode_domain(event)) for event in events])
        ),
        "event_count": len(events),
        "owner_count": len(expected),
    }


def compare_population_twins(
    reference: Mapping[str, object], profiled: Mapping[str, object]
) -> tuple[str, ...]:
    """Return only field names; never report divergent world or owner payloads."""
    mismatches = []
    if reference["mode"] != "reference" or profiled["mode"] != "profiled":
        mismatches.append("mode")
    if reference["fixture"] != profiled["fixture"]:
        mismatches.append("fixture")
    for name in ("science", "coverage", "read_oracles", "replay"):
        left = reference.get(name)
        right = profiled.get(name)
        if left is None or right is None:
            mismatches.append(name)
        elif type(left) is dict and type(right) is dict:
            mismatches.extend(
                f"{name}.{key}"
                for key in sorted(left.keys() | right.keys())
                if key not in left
                or key not in right
                or canonical_json(left[key]) != canonical_json(right[key])
            )
        elif canonical_json(left) != canonical_json(right):
            mismatches.append(name)
    return tuple(mismatches)


def _replay_targets(record: object, side: str) -> dict[int, dict[str, str | None]]:
    """Normalize boundary digests; reject duplicates and unverified surfaces."""
    if type(record) is not dict or not record:
        raise ValueError(f"population_replay_{side}_missing")
    normalized: dict[int, dict[str, str | None]] = {}
    for key, row in record.items():
        if (
            type(key) is not str
            or not key.isascii()
            or not key.isdecimal()
            or str(int(key)) != key
            or int(key) <= 0
        ):
            raise ValueError(f"population_replay_{side}_boundary_invalid")
        boundary = int(key)
        if boundary in normalized:
            raise ValueError(f"population_replay_{side}_duplicate_boundary")
        if type(row) is not dict or set(row) != {"objective", "observations"}:
            raise ValueError(f"population_replay_{side}_surface_invalid")
        for value in row.values():
            if value is not None and (
                type(value) is not str or re.fullmatch("[0-9a-f]{64}", value) is None
            ):
                raise ValueError(f"population_replay_{side}_digest_invalid")
        normalized[boundary] = row
    return normalized


def compare_population_replay(
    live: dict[str, dict[str, str | None]],
    replay: dict[str, dict[str, str | None]],
) -> dict[str, tuple[str, ...]]:
    """Classify objective parity separately from restored observations.

    Returns boundary-tagged surface names only. Qualification treats objective
    mismatches as hard failures and observation divergences as durable-lane
    disqualifiers; neither may be compared approximately. A missing surface is
    reported as a divergence; callers that can distinguish an unavailable live
    oracle must classify that evidence separately.
    """
    left = _replay_targets(live, "live")
    right = _replay_targets(replay, "replay")
    objectives: list[str] = []
    observations: list[str] = []
    for boundary in sorted(left.keys() | right.keys()):
        label = str(boundary)
        live_row = left.get(boundary)
        replay_row = right.get(boundary)
        if live_row is None or replay_row is None:
            objectives.append(f"{label}:objective")
            continue
        if live_row["objective"] != replay_row["objective"]:
            objectives.append(f"{label}:objective")
        if live_row["observations"] != replay_row["observations"]:
            observations.append(f"{label}:observation")
    return {
        "objective_mismatches": tuple(objectives),
        "observation_divergences": tuple(observations),
    }


def compare_population_science(
    first: Mapping[str, Any], second: Mapping[str, Any], *, cross_backend: bool = False
) -> tuple[str, ...]:
    """Compare capture twins or V3 backend twins with only the known exclusion."""
    first_science, second_science = first["science"], second["science"]
    if cross_backend and (
        first["fixture"]["scenario_fingerprint"]
        != second["fixture"]["scenario_fingerprint"]
    ):
        return ("fixture.scenario_fingerprint",)
    return tuple(
        key
        for key in sorted(first_science.keys() | second_science.keys())
        if not (cross_backend and key == "result")
        and (
            key not in first_science
            or key not in second_science
            or canonical_json(first_science[key]) != canonical_json(second_science[key])
        )
    )
