"""Neutral immutable organization-lineage snapshot contracts."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Final, Literal

from world.identifiers import require_exact_nonneg_int, require_stable_id

__all__ = [
    "MAX_ORGANIZATION_LINEAGE_SNAPSHOT_BYTES",
    "ORGANIZATION_LINEAGE_NODE_PREFIX",
    "ORGANIZATION_LINEAGE_POLICY_VERSION",
    "ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA",
    "OrganizationLineageCoverageDelta",
    "OrganizationLineageEvidenceChange",
    "OrganizationLineageNode",
    "OrganizationLineageObjectiveFact",
    "OrganizationLineageSnapshot",
    "OrganizationLineageSnapshotError",
    "OrganizationLineageTransition",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "simulation.organization_lineage_models"
)

ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA: Final[str] = "organization-lineage-snapshot-v1"
ORGANIZATION_LINEAGE_POLICY_VERSION: Final[str] = "organization-lineage.v1"
ORGANIZATION_LINEAGE_NODE_PREFIX: Final[str] = "orgln-"
MAX_ORGANIZATION_LINEAGE_SNAPSHOT_BYTES: Final[int] = 16 * 1024 * 1024

TransitionKind = Literal[
    "split", "merge", "dissolve", "create_successor", "absorb"
]
TransitionStatus = Literal[
    "owner_observed", "evidenced", "declared", "unresolved"
]
EvidenceChangeKind = Literal["added", "changed", "no_longer_observed"]
EvidenceAttribution = Literal["independently_observed", "carried_or_unverified"]
ClaimLane = Literal["record", "resource", "role", "membership"]


class OrganizationLineageSnapshotError(ValueError):
    """Fail-closed snapshot contract violation."""

    @property
    def reason_code(self) -> str:
        if not self.args:
            return "organization_lineage_snapshot_invalid"
        return str(self.args[0])


def _fail(code: str) -> None:
    raise OrganizationLineageSnapshotError(code)


@dataclass(frozen=True, slots=True)
class OrganizationLineageCoverageDelta:
    """One owner's coverage status at a sealed boundary."""

    owner_agent_id: str
    observed_boundary: int
    status: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        object.__setattr__(
            self,
            "observed_boundary",
            require_exact_nonneg_int("observed_boundary", self.observed_boundary),
        )
        object.__setattr__(
            self, "status", require_stable_id("status", self.status)
        )


@dataclass(frozen=True, slots=True)
class OrganizationLineageNode:
    """One owner-qualified historical organization concept node."""

    node_id: str
    owner_agent_id: str
    organization_id: str
    concept_key: str
    creation_tick: int
    first_seen_boundary: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "node_id", require_stable_id("node_id", self.node_id)
        )
        if not self.node_id.startswith(ORGANIZATION_LINEAGE_NODE_PREFIX):
            _fail("organization_lineage_snapshot_invalid_node")
        object.__setattr__(
            self,
            "owner_agent_id",
            require_stable_id("owner_agent_id", self.owner_agent_id),
        )
        object.__setattr__(
            self,
            "organization_id",
            require_stable_id("organization_id", self.organization_id),
        )
        object.__setattr__(
            self, "concept_key", require_stable_id("concept_key", self.concept_key)
        )
        object.__setattr__(
            self,
            "creation_tick",
            require_exact_nonneg_int("creation_tick", self.creation_tick),
        )
        object.__setattr__(
            self,
            "first_seen_boundary",
            require_exact_nonneg_int("first_seen_boundary", self.first_seen_boundary),
        )


@dataclass(frozen=True, slots=True)
class OrganizationLineageTransition:
    """One attributed predecessor→successor historical edge."""

    transition_id: str
    kind: TransitionKind
    provenance: Literal["native", "declaration"]
    status: TransitionStatus
    predecessor_node_ids: tuple[str, ...]
    successor_node_ids: tuple[str, ...]
    effective_tick: int | None
    observed_boundary: int
    owner_agent_id: str | None
    source_id: str
    carrier: str | None = None
    notices: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "transition_id",
            require_stable_id("transition_id", self.transition_id),
        )
        if self.kind not in {
            "split",
            "merge",
            "dissolve",
            "create_successor",
            "absorb",
        }:
            _fail("organization_lineage_snapshot_invalid_kind")
        if self.provenance not in {"native", "declaration"}:
            _fail("organization_lineage_snapshot_invalid_provenance")
        if self.status not in {
            "owner_observed",
            "evidenced",
            "declared",
            "unresolved",
        }:
            _fail("organization_lineage_snapshot_invalid_status")
        object.__setattr__(
            self,
            "predecessor_node_ids",
            tuple(
                require_stable_id("predecessor_node_id", item)
                for item in self.predecessor_node_ids
            ),
        )
        object.__setattr__(
            self,
            "successor_node_ids",
            tuple(
                require_stable_id("successor_node_id", item)
                for item in self.successor_node_ids
            ),
        )
        if self.effective_tick is not None:
            object.__setattr__(
                self,
                "effective_tick",
                require_exact_nonneg_int("effective_tick", self.effective_tick),
            )
        object.__setattr__(
            self,
            "observed_boundary",
            require_exact_nonneg_int("observed_boundary", self.observed_boundary),
        )
        if self.owner_agent_id is not None:
            object.__setattr__(
                self,
                "owner_agent_id",
                require_stable_id("owner_agent_id", self.owner_agent_id),
            )
        object.__setattr__(
            self, "source_id", require_stable_id("source_id", self.source_id)
        )
        if self.carrier is not None:
            object.__setattr__(
                self, "carrier", require_stable_id("carrier", self.carrier)
            )
        object.__setattr__(
            self,
            "notices",
            tuple(require_stable_id("notice", item) for item in self.notices),
        )
        if (
            self.provenance == "declaration"
            and self.carrier in {"direct_delivery", "forwarded_testimony"}
            and self.effective_tick is not None
            and self.effective_tick >= self.observed_boundary
        ):
            _fail("organization_lineage_snapshot_invalid_timeline")


@dataclass(frozen=True, slots=True)
class OrganizationLineageEvidenceChange:
    """One dated claim-lane change for a historical node."""

    node_id: str
    lane: ClaimLane
    reference: str
    observed_boundary: int
    change: EvidenceChangeKind
    status_token: str
    evidence_ref_digests: tuple[str, ...]
    first_tick: int
    last_tick: int
    attribution: EvidenceAttribution

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "node_id", require_stable_id("node_id", self.node_id)
        )
        if self.lane not in {"record", "resource", "role", "membership"}:
            _fail("organization_lineage_snapshot_invalid_lane")
        object.__setattr__(
            self, "reference", require_stable_id("reference", self.reference)
        )
        object.__setattr__(
            self,
            "observed_boundary",
            require_exact_nonneg_int("observed_boundary", self.observed_boundary),
        )
        if self.change not in {"added", "changed", "no_longer_observed"}:
            _fail("organization_lineage_snapshot_invalid_change")
        object.__setattr__(
            self, "status_token", require_stable_id("status_token", self.status_token)
        )
        object.__setattr__(
            self,
            "evidence_ref_digests",
            tuple(
                require_stable_id("evidence_ref_digest", item)
                for item in self.evidence_ref_digests
            ),
        )
        object.__setattr__(
            self, "first_tick", require_exact_nonneg_int("first_tick", self.first_tick)
        )
        object.__setattr__(
            self, "last_tick", require_exact_nonneg_int("last_tick", self.last_tick)
        )
        if self.attribution not in {
            "independently_observed",
            "carried_or_unverified",
        }:
            _fail("organization_lineage_snapshot_invalid_attribution")


@dataclass(frozen=True, slots=True)
class OrganizationLineageObjectiveFact:
    """One typed objective physical association observation."""

    node_id: str
    lane: ClaimLane
    reference: str
    observed_boundary: int
    fact_kind: str
    physical_ref: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "node_id", require_stable_id("node_id", self.node_id)
        )
        if self.lane not in {"record", "resource", "role", "membership"}:
            _fail("organization_lineage_snapshot_invalid_lane")
        object.__setattr__(
            self, "reference", require_stable_id("reference", self.reference)
        )
        object.__setattr__(
            self,
            "observed_boundary",
            require_exact_nonneg_int("observed_boundary", self.observed_boundary),
        )
        object.__setattr__(
            self, "fact_kind", require_stable_id("fact_kind", self.fact_kind)
        )
        object.__setattr__(
            self, "physical_ref", require_stable_id("physical_ref", self.physical_ref)
        )


@dataclass(frozen=True, slots=True)
class OrganizationLineageSnapshot:
    """Immutable historical organization-lineage report."""

    schema_version: str
    policy_version: str
    run_id: str
    config_fingerprint: str
    ticks_committed: int
    last_covered_boundary: int
    coverage_reason: str
    coverage_deltas: tuple[OrganizationLineageCoverageDelta, ...]
    nodes: tuple[OrganizationLineageNode, ...]
    transitions: tuple[OrganizationLineageTransition, ...]
    evidence_changes: tuple[OrganizationLineageEvidenceChange, ...]
    objective_facts: tuple[OrganizationLineageObjectiveFact, ...] = ()

    def __post_init__(self) -> None:
        if self.schema_version != ORGANIZATION_LINEAGE_SNAPSHOT_SCHEMA:
            _fail("organization_lineage_snapshot_schema_mismatch")
        if self.policy_version != ORGANIZATION_LINEAGE_POLICY_VERSION:
            _fail("organization_lineage_snapshot_policy_mismatch")
        object.__setattr__(self, "run_id", require_stable_id("run_id", self.run_id))
        object.__setattr__(
            self,
            "config_fingerprint",
            require_stable_id("config_fingerprint", self.config_fingerprint),
        )
        object.__setattr__(
            self,
            "ticks_committed",
            require_exact_nonneg_int("ticks_committed", self.ticks_committed),
        )
        object.__setattr__(
            self,
            "last_covered_boundary",
            require_exact_nonneg_int(
                "last_covered_boundary", self.last_covered_boundary
            ),
        )
        object.__setattr__(
            self,
            "coverage_reason",
            require_stable_id("coverage_reason", self.coverage_reason),
        )
        node_ids = [node.node_id for node in self.nodes]
        if len(set(node_ids)) != len(node_ids):
            _fail("organization_lineage_snapshot_duplicate_node")
        known = set(node_ids)
        for transition in self.transitions:
            for endpoint in (
                *transition.predecessor_node_ids,
                *transition.successor_node_ids,
            ):
                if endpoint not in known:
                    _fail("organization_lineage_snapshot_unknown_node")
            if transition.observed_boundary > self.last_covered_boundary:
                _fail("organization_lineage_snapshot_future_evidence")
        for change in self.evidence_changes:
            if change.node_id not in known:
                _fail("organization_lineage_snapshot_unknown_node")
            if change.observed_boundary > self.last_covered_boundary:
                _fail("organization_lineage_snapshot_future_evidence")
        for fact in self.objective_facts:
            if fact.node_id not in known:
                _fail("organization_lineage_snapshot_unknown_node")
            if fact.observed_boundary > self.last_covered_boundary:
                _fail("organization_lineage_snapshot_future_evidence")
        _LOG.debug(
            "organization_lineage_snapshot_validated run_id=%s nodes=%s "
            "transitions=%s evidence_changes=%s",
            self.run_id,
            len(self.nodes),
            len(self.transitions),
            len(self.evidence_changes),
        )
