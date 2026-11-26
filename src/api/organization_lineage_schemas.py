"""Strict response DTOs for historical organization-lineage routes."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

__all__ = [
    "OrganizationLineageCoverageOut",
    "OrganizationLineageEvidenceChangeOut",
    "OrganizationLineageNodeHistoryOut",
    "OrganizationLineageNodeOut",
    "OrganizationLineageNodesOut",
    "OrganizationLineageObjectiveFactOut",
    "OrganizationLineageTransitionOut",
]


class OrganizationLineageCoverageOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    count: int = Field(ge=0)


class OrganizationLineageNodeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    owner_agent_id: str
    organization_id: str
    creation_tick: int = Field(ge=0)
    first_seen_boundary: int = Field(ge=0)


class OrganizationLineageTransitionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transition_id: str
    kind: Literal["split", "merge", "dissolve", "create_successor", "absorb"]
    provenance: Literal["native", "declaration"]
    status: Literal["owner_observed", "evidenced", "declared", "unresolved"]
    predecessor_node_ids: tuple[str, ...]
    successor_node_ids: tuple[str, ...]
    effective_tick: int | None = Field(default=None, ge=0)
    observed_boundary: int = Field(ge=0)
    owner_agent_id: str | None = None
    source_id: str
    carrier: str | None = None
    notices: tuple[str, ...] = ()


class OrganizationLineageEvidenceChangeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    lane: Literal["record", "resource", "role", "membership"]
    reference: str
    observed_boundary: int = Field(ge=0)
    change: Literal["added", "changed", "no_longer_observed"]
    status_token: str
    evidence_ref_digests: tuple[str, ...]
    first_tick: int = Field(ge=0)
    last_tick: int = Field(ge=0)
    attribution: Literal["independently_observed", "carried_or_unverified"]


class OrganizationLineageObjectiveFactOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    lane: Literal["record", "resource", "role", "membership"]
    reference: str
    observed_boundary: int = Field(ge=0)
    fact_kind: str
    physical_ref: str


class OrganizationLineageNodesOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_digest: str
    publication_id: str
    as_of: int = Field(ge=0)
    ticks_committed: int = Field(ge=0)
    last_covered_boundary: int = Field(ge=0)
    coverage: tuple[OrganizationLineageCoverageOut, ...]
    items: tuple[OrganizationLineageNodeOut, ...]
    next_cursor: str | None = None


class OrganizationLineageNodeHistoryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_digest: str
    publication_id: str
    node_id: str
    view: Literal[
        "transitions",
        "records",
        "resources",
        "roles",
        "membership_claims",
        "physical_facts",
    ]
    as_of: int = Field(ge=0)
    ticks_committed: int = Field(ge=0)
    last_covered_boundary: int = Field(ge=0)
    coverage: tuple[OrganizationLineageCoverageOut, ...]
    items: tuple[
        OrganizationLineageTransitionOut
        | OrganizationLineageEvidenceChangeOut
        | OrganizationLineageObjectiveFactOut,
        ...,
    ]
    next_cursor: str | None = None
