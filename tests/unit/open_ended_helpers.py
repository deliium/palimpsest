"""Shared synthetic observation builder for V4-67 case-extractor tests."""

from __future__ import annotations

from collections.abc import Mapping
from types import SimpleNamespace

from experiments.open_ended_benchmark_evidence import (
    OpenEndedBoundaryFacts,
    OpenEndedObservation,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedProfile,
)
from experiments.open_ended_benchmark_suite import registry


def assignment(case_id: str, variant_id: str = "controlled") -> OpenEndedAssignment:
    return next(
        item
        for item in registry().assignments(
            OpenEndedProfile.MECHANISM
            if variant_id == "controlled"
            else OpenEndedProfile.RESEARCH,
            case_ids=(case_id,),
        )
        if item.variant_id == variant_id
    )


def observation(
    case_id: str,
    facts: Mapping[str, object],
    *,
    ticks: int = 192,
    variant_id: str = "controlled",
) -> OpenEndedObservation:
    item = assignment(case_id, variant_id)
    result = SimpleNamespace(
        ticks_committed=ticks,
        objective_state_hash="a" * 64,
        stop_reason=SimpleNamespace(value="max_ticks"),
    )
    boundary = OpenEndedBoundaryFacts(
        tick=ticks,
        objective_state_hash="a" * 64,
        event_count=1,
        owner_ids=("agent-1",),
        active_owner_count=1,
    )
    return OpenEndedObservation(
        assignment=item,
        result=result,  # type: ignore[arg-type]
        attempt_receipts=(),
        boundaries=(boundary,),
        probe_failures=(),
        config_fingerprint="b" * 64,
        schema_version="runner-config-v56",
        wire_schema_version="runner-config-v56",
        enabled_capabilities=(),
        capture_support={},
        case_facts=facts,
    )
