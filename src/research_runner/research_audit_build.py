"""Composition helpers for research-audit build identity.

This module resolves facts that only the outer research composition can know:
the installed package version, the injected source revision, and the optional
trusted packaging inputs supplied by the release environment. It never shells
out, inspects Git, or infers identity from timestamps or branch names.
"""

from __future__ import annotations

import os
import platform
import sys
from collections.abc import Mapping
from typing import Final

from research_runner.composition import (
    CODE_REVISION_ENV,
    resolve_code_revision,
    resolve_package_version,
)
from simulation.research_audit import (
    ResearchAuditBuild,
    ResearchAuditDigest,
    ResearchAuditReasonCode,
    ResearchAuditSourceState,
    ResearchAuditText,
)

__all__ = [
    "RESEARCH_BUILD_DIGEST_ENV",
    "RESEARCH_SOURCE_STATE_ENV",
    "resolve_research_build_identity",
]

RESEARCH_BUILD_DIGEST_ENV: Final[str] = "PALIMPSEST_RESEARCH_BUILD_DIGEST"
RESEARCH_SOURCE_STATE_ENV: Final[str] = "PALIMPSEST_RESEARCH_SOURCE_STATE"

_SOURCE_STATES: Final[frozenset[str]] = frozenset(
    {state.value for state in ResearchAuditSourceState}
)


def _text_or_unavailable(
    value: str,
) -> ResearchAuditText:
    if value:
        return ResearchAuditText.present(value)
    return ResearchAuditText.unavailable(ResearchAuditReasonCode.ORIGIN_UNKNOWN)


def _source_state(environment: Mapping[str, str]) -> ResearchAuditSourceState:
    raw = environment.get(RESEARCH_SOURCE_STATE_ENV, "")
    if not raw:
        return ResearchAuditSourceState.UNKNOWN
    normalized = raw.strip().lower()
    if normalized not in _SOURCE_STATES:
        raise ValueError(
            "PALIMPSEST_RESEARCH_SOURCE_STATE must be clean, dirty, or unknown"
        )
    return ResearchAuditSourceState(normalized)


def _build_digest(environment: Mapping[str, str]) -> ResearchAuditDigest:
    raw = environment.get(RESEARCH_BUILD_DIGEST_ENV, "")
    if not raw:
        return ResearchAuditDigest.unavailable(ResearchAuditReasonCode.ORIGIN_UNKNOWN)
    return ResearchAuditDigest.present(raw.strip().lower())


def resolve_research_build_identity(
    *,
    injected_revision: str | None = None,
    environment: Mapping[str, str] | None = None,
    runtime_platform: str | None = None,
    dependency_identity: str | None = None,
) -> ResearchAuditBuild:
    """Resolve trusted build identity once per launch.

    A revision string alone is provenance, not a build attestation. A missing
    digest stays an explicit ``origin_unknown`` gap rather than inventing one.
    """

    env = os.environ if environment is None else environment
    revision = resolve_code_revision(
        injected=(
            injected_revision
            if injected_revision is not None
            else env.get(CODE_REVISION_ENV, "")
        )
    )
    runtime = runtime_platform or (
        f"{platform.python_implementation()}-{platform.python_version()}-"
        f"{sys.platform}-{platform.machine()}"
    )
    dependency = dependency_identity or f"python-{platform.python_version()}"
    return ResearchAuditBuild(
        package_version=ResearchAuditText.present(resolve_package_version()),
        source_revision=_text_or_unavailable(revision),
        build_digest=_build_digest(env),
        source_state=_source_state(env),
        runtime_platform=ResearchAuditText.present(runtime),
        dependency_identity=ResearchAuditText.present(dependency),
    )
