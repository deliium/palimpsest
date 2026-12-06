"""Primary endpoints and matched comparisons for V4-65 causal studies.

Endpoint folds are pure functions over verified objective evidence. They never
rerun cognition, read owner-private ledgers, or infer meaning from marks.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final, cast

from agents.cognition.mediation_communication import parse_mediation_relation
from analysis.statistical_experiments import compare_paired_samples
from experiments.causal_intervention_design import (
    CausalInterventionManifest,
)
from experiments.causal_intervention_presets import (
    get_causal_preset,
    resolve_reference_mark_digest,
)
from world.artifacts import marks_sha256
from world.events import (
    Asked,
    DiseaseStateChanged,
    JourneyArrived,
    JourneyStarted,
    RepositoryIndexed,
    RepositoryMaintained,
    RepositoryMemberDeposited,
    RepositoryMemberRetrieved,
    Talked,
    Told,
    WorldEvent,
)

__all__ = [
    "CAUSAL_REPORT_SCHEMA",
    "CausalAssignmentOutcome",
    "CausalEndpointValue",
    "CausalTerminalEvidence",
    "build_causal_report",
    "decode_terminal_evidence",
    "encode_terminal_evidence",
    "evaluate_endpoint",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "experiments.causal_intervention_report"
)

CAUSAL_REPORT_SCHEMA: Final[str] = "causal-intervention-report-v1"
_ENDPOINT_METHOD: Final[str] = "causal-endpoint-v1"
_COMPLETED: Final[str] = "completed"
_SETTLED: Final[frozenset[str]] = frozenset(
    {"completed", "ineligible", "failed", "failed_partial", "no_effect"}
)


@dataclass(frozen=True, slots=True)
class CausalEndpointValue:
    endpoint_id: str
    method: str
    value: float | None
    coverage: str
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if not self.endpoint_id:
            raise ValueError("endpoint_id required")
        if self.method != _ENDPOINT_METHOD:
            raise ValueError("unsupported endpoint method")
        if self.value is not None and not isinstance(self.value, (int, float)):
            raise TypeError("endpoint value must be numeric or None")
        if self.coverage not in {"complete", "partial", "unavailable"}:
            raise ValueError("unsupported endpoint coverage")

    def to_document(self) -> dict[str, object]:
        return {
            "endpoint_id": self.endpoint_id,
            "method": self.method,
            "value": self.value,
            "coverage": self.coverage,
            "reason_code": self.reason_code,
        }


@dataclass(frozen=True, slots=True)
class CausalTerminalEvidence:
    """Bounded objective state needed by the registered endpoint folds."""

    tick: int
    revision: int
    artifacts: Mapping[str, tuple[tuple[str, ...], str]]
    infrastructure: Mapping[str, tuple[str | None, str | None, str]]
    repositories: Mapping[str, int]

    def __post_init__(self) -> None:
        for name, value in (("tick", self.tick), ("revision", self.revision)):
            if isinstance(value, bool) or type(value) is not int or value < 0:
                raise ValueError(f"{name} must be a non-negative int")
        object.__setattr__(self, "artifacts", dict(self.artifacts))
        object.__setattr__(self, "infrastructure", dict(self.infrastructure))
        object.__setattr__(self, "repositories", dict(self.repositories))


@dataclass(frozen=True, slots=True)
class CausalAssignmentOutcome:
    assignment_id: str
    arm_id: str
    role: str
    seed: int
    status: str
    reason_code: str | None
    endpoint: CausalEndpointValue | None
    boundary_document: Mapping[str, object] | None = None
    evidence_digest: str | None = None

    def to_document(self) -> dict[str, object]:
        return {
            "assignment_id": self.assignment_id,
            "arm_id": self.arm_id,
            "role": self.role,
            "seed": self.seed,
            "status": self.status,
            "reason_code": self.reason_code,
            "endpoint": (
                None if self.endpoint is None else self.endpoint.to_document()
            ),
            "boundary_document": (
                None
                if self.boundary_document is None
                else dict(self.boundary_document)
            ),
            "evidence_digest": self.evidence_digest,
        }


def _event_ticks(
    events: Sequence[WorldEvent], *, fork: int, horizon: int
) -> list[WorldEvent]:
    return [event for event in events if fork <= event.tick < horizon]


def _mediation_count(events: Sequence[WorldEvent], *, fork: int, horizon: int) -> int:
    count = 0
    for event in _event_ticks(events, fork=fork, horizon=horizon):
        details = cast(Any, event.details)
        if type(details) not in {Talked, Asked, Told}:
            continue
        relations = details.utterance.content.relations
        if any(
            parse_mediation_relation(relation) is not None
            for relation in relations
        ):
            count += 1
    return count


def _repository_retrievals(
    events: Sequence[WorldEvent], *, repository_id: str, fork: int, horizon: int
) -> int:
    return sum(
        1
        for event in _event_ticks(events, fork=fork, horizon=horizon)
        if type(event.details) is RepositoryMemberRetrieved
        and cast(Any, event.details).repository_id.value == repository_id
    )


def _repository_operations(
    events: Sequence[WorldEvent],
    *,
    repository_id: str,
    actor_id: str,
    fork: int,
    horizon: int,
) -> int:
    kinds = (
        RepositoryMemberDeposited,
        RepositoryMemberRetrieved,
        RepositoryMaintained,
        RepositoryIndexed,
    )
    return sum(
        1
        for event in _event_ticks(events, fork=fork, horizon=horizon)
        if type(event.details) in kinds
        and cast(Any, event.details).repository_id.value == repository_id
        and event.actor_id is not None
        and event.actor_id.value == actor_id
    )


def _journeys_started_on_edge(
    events: Sequence[WorldEvent],
    *,
    left: str,
    right: str,
    fork: int,
    horizon: int,
) -> int:
    edge = {left, right}
    count = 0
    for event in _event_ticks(events, fork=fork, horizon=horizon):
        if type(event.details) is not JourneyStarted:
            continue
        if event.tick != fork:
            continue
        journey = cast(Any, event.details).journey
        if {
            journey.origin_location_id.value,
            journey.destination_location_id.value,
        } == edge:
            count += 1
    return count


def _journeys_arrived_on_edge(
    events: Sequence[WorldEvent],
    *,
    left: str,
    right: str,
    fork: int,
    horizon: int,
) -> int:
    edge = {left, right}
    count = 0
    for event in _event_ticks(events, fork=fork, horizon=horizon):
        if type(event.details) is not JourneyArrived:
            continue
        details = cast(Any, event.details)
        if {
            details.origin_location_id.value,
            details.destination_location_id.value,
        } == edge:
            count += 1
    return count


def _agents_entering_active(
    events: Sequence[WorldEvent], *, fork: int, horizon: int
) -> int:
    bodies: set[str] = set()
    for event in _event_ticks(events, fork=fork, horizon=horizon):
        if type(event.details) is not DiseaseStateChanged:
            continue
        details = cast(Any, event.details)
        before = details.before
        after = details.after
        if after is None or after.phase != "active":
            continue
        if before is not None and before.phase == "active":
            continue
        bodies.add(details.body_id.value)
    return len(bodies)


def evaluate_endpoint(
    *,
    manifest: CausalInterventionManifest,
    targets: Mapping[str, str],
    events: Sequence[WorldEvent],
    terminal: CausalTerminalEvidence,
) -> CausalEndpointValue:
    """Fold one registered primary endpoint from retained objective evidence."""
    preset = get_causal_preset(manifest.descriptor.preset_id)
    endpoint_id = manifest.descriptor.endpoint.endpoint_id
    fork = manifest.descriptor.fork_tick
    horizon = manifest.descriptor.horizon
    coverage = (
        "complete" if terminal.tick == horizon else "partial"
    )
    value: float | None
    if endpoint_id == "repository_member_retrievals":
        repository_id = targets.get("archive-main")
        if repository_id is None:
            return CausalEndpointValue(
                endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "target_missing"
            )
        value = float(
            _repository_retrievals(
                events, repository_id=repository_id, fork=fork, horizon=horizon
            )
        )
    elif endpoint_id == "record_reference_mark_present":
        artifact_id = targets.get("record-source")
        if artifact_id is None:
            return CausalEndpointValue(
                endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "target_missing"
            )
        artifact_row = terminal.artifacts.get(artifact_id)
        if artifact_row is None:
            return CausalEndpointValue(
                endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "target_missing"
            )
        marks, _integrity = artifact_row
        value = 1.0 if marks_sha256(marks) == resolve_reference_mark_digest() else 0.0
    elif endpoint_id == "technology_source_intact":
        artifact_id = targets.get("technology-source")
        if artifact_id is None:
            return CausalEndpointValue(
                endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "target_missing"
            )
        artifact_row = terminal.artifacts.get(artifact_id)
        if artifact_row is None:
            return CausalEndpointValue(
                endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "target_missing"
            )
        _marks, integrity = artifact_row
        value = 1.0 if integrity == "intact" else 0.0
    elif endpoint_id == "repository_operations_by_target":
        repository_id = targets.get("archive-main")
        actor_id = targets.get("outsider")
        if repository_id is None or actor_id is None:
            return CausalEndpointValue(
                endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "target_missing"
            )
        value = float(
            _repository_operations(
                events,
                repository_id=repository_id,
                actor_id=actor_id,
                fork=fork,
                horizon=horizon,
            )
        )
    elif endpoint_id == "mediation_communications":
        value = float(_mediation_count(events, fork=fork, horizon=horizon))
    elif endpoint_id == "journeys_started_on_edge":
        left = targets.get("route-west")
        right = targets.get("route-east")
        if left is None or right is None:
            return CausalEndpointValue(
                endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "target_missing"
            )
        value = float(
            _journeys_started_on_edge(
                events, left=left, right=right, fork=fork, horizon=horizon
            )
        )
    elif endpoint_id == "agents_entering_active_disease":
        value = float(_agents_entering_active(events, fork=fork, horizon=horizon))
    elif endpoint_id == "journeys_arrived_on_asset_edge":
        asset_id = targets.get("road-asset")
        if asset_id is None:
            return CausalEndpointValue(
                endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "target_missing"
            )
        infra_row = terminal.infrastructure.get(asset_id)
        if infra_row is None or infra_row[0] is None or infra_row[1] is None:
            return CausalEndpointValue(
                endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "target_missing"
            )
        value = float(
            _journeys_arrived_on_edge(
                events,
                left=infra_row[0],
                right=infra_row[1],
                fork=fork,
                horizon=horizon,
            )
        )
    else:
        return CausalEndpointValue(
            endpoint_id, _ENDPOINT_METHOD, None, "unavailable", "unsupported_endpoint"
        )
    _LOG.debug(
        "causal_endpoint_evaluated preset_id=%s endpoint_id=%s value=%s",
        preset.preset_id,
        endpoint_id,
        value,
    )
    return CausalEndpointValue(endpoint_id, _ENDPOINT_METHOD, value, coverage)


def encode_terminal_evidence(evidence: CausalTerminalEvidence) -> dict[str, object]:
    return {
        "tick": evidence.tick,
        "revision": evidence.revision,
        "artifacts": {
            key: {"marks": list(marks), "integrity": integrity}
            for key, (marks, integrity) in evidence.artifacts.items()
        },
        "infrastructure": {
            key: {
                "location_id": location_id,
                "endpoint_location_id": endpoint_id,
                "status": status,
            }
            for key, (location_id, endpoint_id, status) in (
                evidence.infrastructure.items()
            )
        },
        "repositories": dict(evidence.repositories),
    }


def decode_terminal_evidence(document: Mapping[str, object]) -> CausalTerminalEvidence:
    artifacts_value = document["artifacts"]
    infrastructure_value = document["infrastructure"]
    repositories_value = document["repositories"]
    if type(artifacts_value) is not dict or type(infrastructure_value) is not dict:
        raise ValueError("invalid terminal evidence")
    if type(repositories_value) is not dict:
        raise ValueError("invalid terminal evidence")
    artifacts: dict[str, tuple[tuple[str, ...], str]] = {}
    for key, raw in artifacts_value.items():
        if type(raw) is not dict:
            raise ValueError("invalid terminal artifact")
        marks_value = raw["marks"]
        if type(marks_value) is not list:
            raise ValueError("invalid terminal artifact marks")
        artifacts[str(key)] = (
            tuple(str(mark) for mark in marks_value),
            str(raw["integrity"]),
        )
    infrastructure: dict[str, tuple[str | None, str | None, str]] = {}
    for key, raw in infrastructure_value.items():
        if type(raw) is not dict:
            raise ValueError("invalid terminal infrastructure")
        infrastructure[str(key)] = (
            None if raw["location_id"] is None else str(raw["location_id"]),
            None
            if raw["endpoint_location_id"] is None
            else str(raw["endpoint_location_id"]),
            str(raw["status"]),
        )
    repositories = {
        str(key): int(cast(int, value))
        for key, value in repositories_value.items()
    }
    return CausalTerminalEvidence(
        tick=int(cast(int, document["tick"])),
        revision=int(cast(int, document["revision"])),
        artifacts=artifacts,
        infrastructure=infrastructure,
        repositories=repositories,
    )


def build_causal_report(
    manifest: CausalInterventionManifest,
    outcomes: Sequence[CausalAssignmentOutcome],
    *,
    confidence: float = 0.95,
) -> dict[str, object]:
    """Join terminal dispositions to ordered treatment-minus-control contrasts."""
    by_key = {(row.seed, row.arm_id): row for row in manifest.roster}
    if {(row.seed, row.arm_id) for row in outcomes} != set(by_key):
        raise ValueError("causal_report_roster_mismatch")
    provisional = any(row.status not in _SETTLED for row in outcomes)
    outcome_by_key = {(row.seed, row.arm_id): row for row in outcomes}
    control_arms = {
        row.arm_id for row in manifest.roster if row.role == "control"
    }
    if len(control_arms) != 1:
        raise ValueError("causal_report_control_mismatch")
    control_arm = next(iter(control_arms))
    contrasts: list[dict[str, object]] = []
    for arm in manifest.spec.arms:
        if arm.arm_id == control_arm:
            continue
        pairs: list[tuple[float, float]] = []
        retained: list[int] = []
        excluded: list[dict[str, object]] = []
        control_values: list[object] = []
        treatment_values: list[object] = []
        for seed in manifest.spec.seeds:
            control = outcome_by_key[(seed, control_arm)]
            treatment = outcome_by_key[(seed, arm.arm_id)]
            if (
                control.status == _COMPLETED
                and treatment.status == _COMPLETED
                and control.endpoint is not None
                and treatment.endpoint is not None
                and control.endpoint.value is not None
                and treatment.endpoint.value is not None
            ):
                pairs.append(
                    (float(control.endpoint.value), float(treatment.endpoint.value))
                )
                retained.append(seed)
                control_values.append(control.endpoint.value)
                treatment_values.append(treatment.endpoint.value)
                continue
            excluded.append(
                {
                    "seed": seed,
                    "control_status": control.status,
                    "control_reason_code": control.reason_code,
                    "treatment_status": treatment.status,
                    "treatment_reason_code": treatment.reason_code,
                }
            )
        comparison = compare_paired_samples(
            pairs,
            confidence=confidence,
            standardized_effect=False,
            is_final=not provisional,
        )
        contrasts.append(
            {
                "arm_id": arm.arm_id,
                "planned_seeds": len(manifest.spec.seeds),
                "retained_seeds": len(retained),
                "excluded_seeds": len(excluded),
                "usable_seed_ids": retained,
                "excluded": excluded,
                "control_values": control_values,
                "treatment_values": treatment_values,
                "n": comparison.n,
                "difference_mean": comparison.difference_mean,
                "difference_sample_sd": comparison.difference_sample_sd,
                "difference_standard_error": comparison.difference_standard_error,
                "degrees_of_freedom": comparison.degrees_of_freedom,
                "interval_low": comparison.interval_low,
                "interval_high": comparison.interval_high,
                "interval_status": comparison.interval_status,
                "status": comparison.status,
                "differences": list(comparison.differences),
            }
        )
    statuses: dict[str, int] = {}
    for row in outcomes:
        statuses[row.status] = statuses.get(row.status, 0) + 1
    return {
        "schema": CAUSAL_REPORT_SCHEMA,
        "ensemble_digest": manifest.ensemble_digest,
        "preset": {
            "preset_id": manifest.descriptor.preset_id,
            "preset_revision": manifest.descriptor.preset_revision,
            "fork_tick": manifest.descriptor.fork_tick,
            "horizon": manifest.descriptor.horizon,
            "endpoint": manifest.descriptor.endpoint.to_document(),
        },
        "provisional": provisional,
        "planned_assignments": len(manifest.roster),
        "terminal_assignments": len(outcomes),
        "status_counts": dict(sorted(statuses.items())),
        "assignments": [row.to_document() for row in outcomes],
        "contrasts": contrasts,
        "confidence": confidence,
    }
