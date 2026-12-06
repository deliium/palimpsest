"""Native-to-manifest helpers for trusted research audit records.

Native workflows resolve their own config, seed, artifact, and report identity.
These helpers only normalize already-resolved facts into the immutable audit
contracts; they never read world authority, replay a run, or invent a value.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from simulation.research_audit import (
    ResearchAuditReference,
    ResearchAuditReferenceKind,
    ResearchAuditText,
    research_audit_science_input_digest,
)

__all__ = [
    "research_audit_reference",
    "research_audit_science_input_digest",
    "research_audit_unit_identity",
]


def research_audit_unit_identity(
    *,
    workflow_kind: str,
    experiment_id: str,
    native_execution_id: str,
    unit_id: str,
) -> tuple[str, str, str, str]:
    """Return the qualified unit key used by every audit record."""

    return (workflow_kind, experiment_id, native_execution_id, unit_id)


def research_audit_reference(
    *,
    reference_kind: ResearchAuditReferenceKind,
    reference_id: str,
    schema_version: str,
    digest: str,
    byte_size: int,
    restricted: bool = True,
) -> ResearchAuditReference:
    """Build one opaque restricted reference from a resolved native object."""

    return ResearchAuditReference(
        reference_kind=reference_kind,
        reference_id=reference_id,
        schema_version=schema_version,
        digest=digest,
        byte_size=byte_size,
        restricted=restricted,
    )


def research_audit_prompt_versions(
    references: Sequence[ResearchAuditText],
) -> tuple[ResearchAuditText, ...]:
    """Keep prompt-version rows in their declared order for audit display."""

    return tuple(references)


def research_audit_seed_comparison_payload(
    payload: Mapping[str, object],
) -> str:
    """Hash executable seed/config fields only, excluding outputs and timings."""

    return research_audit_science_input_digest(payload)
