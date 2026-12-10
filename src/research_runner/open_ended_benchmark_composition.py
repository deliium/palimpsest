"""Composition for ordinary V4-67 benchmark runs and resumable publication."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Final, cast

import experiments.open_ended_benchmark_economy as economy_case_module
import experiments.open_ended_benchmark_environment as environment_case_module
import experiments.open_ended_benchmark_health as health_case_module
import experiments.open_ended_benchmark_inter_society as inter_society_case_module
import experiments.open_ended_benchmark_law as law_case_module
import experiments.open_ended_benchmark_science as science_case_module
from analysis.seed_block_statistics import student_t_interval
from experiments.generational_artifacts import source_identity_preflight
from experiments.open_ended_benchmark_economy import (
    extractors as economy_extractors,
)
from experiments.open_ended_benchmark_environment import (
    extractors as environment_extractors,
)
from experiments.open_ended_benchmark_evidence import Extractor
from experiments.open_ended_benchmark_execution import (
    CaseDriver,
    OpenEndedExecutionError,
    build_cell_from_observation,
    execute_open_ended_assignment,
    execution_status,
)
from experiments.open_ended_benchmark_health import extractors as health_extractors
from experiments.open_ended_benchmark_inter_society import (
    extractors as inter_society_extractors,
)
from experiments.open_ended_benchmark_law import extractors as law_extractors
from experiments.open_ended_benchmark_long_history import (
    extractors as long_history_extractors,
)
from experiments.open_ended_benchmark_long_history import (
    history_fact_collector,
    resolve_history_config,
)
from experiments.open_ended_benchmark_models import (
    OpenEndedAssignment,
    OpenEndedExecutionPolicy,
    OpenEndedLane,
    OpenEndedProfile,
    build_manifest,
    build_report,
)
from experiments.open_ended_benchmark_organizations import (
    extractors as organization_extractors,
)
from experiments.open_ended_benchmark_science import (
    extractors as science_extractors,
)
from experiments.open_ended_benchmark_suite import registry
from experiments.regional_migration_scenario import regional_migration_scenario
from research_runner.open_ended_benchmark_store import (
    OpenEndedBenchmarkStore,
    OpenEndedStoreError,
)
from simulation.runner_models import SimulationRunnerConfig

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.open_ended_benchmark_composition"
)

_SMOKE_ENV: Final[str] = "PALIMPSEST_OPEN_ENDED_BENCHMARK_SMOKE"

# Domain modules opt into native fixture/driver ownership by exporting
# ``resolve_case_fixture(assignment)`` and/or ``case_driver(assignment)``.
# Organizations and long history keep their explicit wiring below.
_DOMAIN_CASE_MODULES: Final[tuple[object, ...]] = (
    law_case_module,
    inter_society_case_module,
    economy_case_module,
    science_case_module,
    health_case_module,
    environment_case_module,
)


class OpenEndedCompositionError(RuntimeError):
    """Fail-closed composition error with a stable code."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _smoke_mode() -> bool:
    return os.environ.get(_SMOKE_ENV) == "1"


def extractors_for(case_id: str) -> Mapping[str, Extractor]:
    """Return the registered extractors for one case, if any."""
    merged: dict[str, Extractor] = {}
    for module in (
        organization_extractors,
        law_extractors,
        inter_society_extractors,
        economy_extractors,
        science_extractors,
        health_extractors,
        environment_extractors,
        long_history_extractors,
    ):
        merged.update(module())
    return {
        check_id: extractor
        for check_id, extractor in merged.items()
        if _check_belongs_to(check_id, case_id)
    }


def _check_belongs_to(check_id: str, case_id: str) -> bool:
    return check_id.startswith(f"{case_id}-")


def resolve_fixture_config(assignment: OpenEndedAssignment) -> SimulationRunnerConfig:
    """Resolve the frozen fixture to a native config.

    This is the generic pre-phase baseline.  Case-specific modules replace the
    resolver entries for their own fixtures while preserving this fallback for
    diagnostics and CLI plumbing.
    """
    horizon = 2 if _smoke_mode() else assignment.horizon_ticks
    if assignment.case_id == "open-ended-history":
        return resolve_history_config(seed=assignment.seed, horizon_ticks=horizon)
    if assignment.case_id == "organization-growth":
        from experiments.open_ended_benchmark_organizations import (
            build_organization_growth_config,
        )

        return build_organization_growth_config(
            seed=assignment.seed, horizon_ticks=horizon
        )
    if assignment.case_id in (
        "organization-decision",
        "organization-representation",
        "organization-continuity",
    ):
        from experiments.open_ended_benchmark_organizations import (
            build_organization_decision_config,
        )

        return build_organization_decision_config(
            seed=assignment.seed, horizon_ticks=horizon
        )
    definition = regional_migration_scenario(seed=assignment.seed, max_ticks=horizon)
    by_id = {item.condition_id: item.runner_config for item in definition.conditions}
    config = by_id["ay-accurate-evidence"]
    for module in _DOMAIN_CASE_MODULES:
        resolver = getattr(module, "resolve_case_fixture", None)
        if callable(resolver):
            resolved = cast(
                SimulationRunnerConfig | None, resolver(assignment)
            )
            if resolved is not None:
                if resolved.stop_policy.max_ticks != horizon:
                    return replace(
                        resolved,
                        stop_policy=replace(resolved.stop_policy, max_ticks=horizon),
                    )
                return resolved
    if config.stop_policy.max_ticks != horizon:
        config = replace(
            config, stop_policy=replace(config.stop_policy, max_ticks=horizon)
        )
    if assignment.case_id == "open-ended-history":
        _LOG.info(
            "open_ended_history_fixture_resolved seed=%s horizon=%s regions=%s",
            assignment.seed,
            horizon,
            config.regions_migration is not None,
        )
    return config


def _as_int(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        return int(value)
    raise TypeError("integer required")


def _object_list(value: object) -> list[object]:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return []


def _object_len(value: object) -> int:
    if isinstance(value, (Mapping, Sequence)) and not isinstance(value, (str, bytes)):
        return len(value)
    return 0


def _assignment_from_payload(payload: Mapping[str, object]) -> OpenEndedAssignment:
    try:
        return OpenEndedAssignment(
            suite_digest=str(payload["suite_digest"]),
            case_id=str(payload["case_id"]),
            variant_id=str(payload["variant_id"]),
            lane=OpenEndedLane(str(payload["lane"])),
            seed=_as_int(payload["seed"]),
            execution_policy=OpenEndedExecutionPolicy(str(payload["execution_policy"])),
            fixture_id=str(payload["fixture_id"]),
            horizon_ticks=_as_int(payload["horizon_ticks"]),
            assignment_id=str(payload["assignment_id"]),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise OpenEndedCompositionError("invalid_manifest_assignment") from exc


def _manifest_assignments(
    manifest: Mapping[str, object],
) -> tuple[OpenEndedAssignment, ...]:
    rows = manifest.get("assignments")
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        raise OpenEndedCompositionError("invalid_manifest_assignments")
    return tuple(
        _assignment_from_payload(row) for row in rows if isinstance(row, Mapping)
    )


def _attempt_ordinal(store: OpenEndedBenchmarkStore, assignment_id: str) -> int:
    return len(store.attempts_for(assignment_id))


def _publish_attempt(
    store: OpenEndedBenchmarkStore,
    assignment: OpenEndedAssignment,
    *,
    status: str,
    ticks_committed: int,
    evidence: str,
    config_fingerprint: str,
    terminal_digest: str | None,
) -> None:
    ordinal = _attempt_ordinal(store, assignment.assignment_id)
    store.publish_attempt(
        assignment.assignment_id,
        ordinal,
        {
            "assignment_id": assignment.assignment_id,
            "attempt_ordinal": ordinal,
            "status": status,
            "ticks_committed": ticks_committed,
            "evidence": evidence,
            "config_fingerprint": config_fingerprint,
            "terminal_digest": terminal_digest,
        },
    )


def _mechanism_driver(case_id: str) -> CaseDriver | None:
    """Return the controlled driver for a wired case."""
    if case_id == "organization-growth":
        from experiments.open_ended_benchmark_organizations import (
            OrganizationGrowthDriver,
        )

        return OrganizationGrowthDriver()
    if case_id == "organization-decision":
        from experiments.open_ended_benchmark_organizations import (
            OrganizationDecisionDriver,
        )

        return OrganizationDecisionDriver()
    if case_id == "organization-representation":
        from experiments.open_ended_benchmark_organizations import (
            OrganizationRepresentationDriver,
        )

        return OrganizationRepresentationDriver()
    if case_id == "organization-continuity":
        from experiments.open_ended_benchmark_organizations import (
            OrganizationContinuityDriver,
        )

        return OrganizationContinuityDriver()
    return None


def mechanism_driver_for(assignment: OpenEndedAssignment) -> CaseDriver | None:
    """Return the controlled driver for a wired case, if one is registered."""
    driver = _mechanism_driver(assignment.case_id)
    if driver is not None:
        return driver
    for module in _DOMAIN_CASE_MODULES:
        factory = getattr(module, "case_driver", None)
        if callable(factory):
            candidate = cast(CaseDriver | None, factory(assignment))
            if candidate is not None:
                return candidate
    return None


def _execute_one(
    store: OpenEndedBenchmarkStore,
    assignment: OpenEndedAssignment,
) -> dict[str, object] | None:
    existing = store.read_cell(assignment.assignment_id)
    if existing is not None:
        if existing.get("execution_status") == "completed":
            _LOG.info(
                "open_ended_resume_skip_completed assignment_id=%s",
                assignment.assignment_id[:16],
            )
            return existing
        if existing.get("execution_status") == "failed":
            _LOG.info(
                "open_ended_resume_skip_failed assignment_id=%s",
                assignment.assignment_id[:16],
            )
            return existing
    config = resolve_fixture_config(assignment)
    driver = (
        mechanism_driver_for(assignment)
        if assignment.execution_policy is OpenEndedExecutionPolicy.MECHANISM
        else None
    )
    collector = (
        history_fact_collector()
        if assignment.case_id == "open-ended-history"
        else None
    )
    try:
        observation = asyncio.run(
            execute_open_ended_assignment(
                assignment,
                config,
                case_driver=driver,
                fact_collector=collector,
            )
        )
    except OpenEndedExecutionError as exc:
        raise OpenEndedCompositionError(exc.code) from exc
    status = execution_status(observation).value
    _publish_attempt(
        store,
        assignment,
        status=status,
        ticks_committed=observation.ticks_committed,
        evidence=(
            "complete"
            if status == "completed"
            else "partial"
            if observation.boundaries
            else "unavailable"
        ),
        config_fingerprint=observation.config_fingerprint,
        terminal_digest=observation.terminal_objective_hash,
    )
    if status == "interrupted":
        _LOG.warning(
            "open_ended_assignment_interrupted assignment_id=%s ticks=%s horizon=%s",
            assignment.assignment_id[:16],
            observation.ticks_committed,
            assignment.horizon_ticks,
        )
        return None
    try:
        cell = build_cell_from_observation(
            observation, extractors=extractors_for(assignment.case_id)
        )
    except OpenEndedExecutionError as exc:
        raise OpenEndedCompositionError(exc.code) from exc
    try:
        store.publish_cell(cell)
    except OpenEndedStoreError as exc:
        raise OpenEndedCompositionError(exc.code) from exc
    return cell


def _initialize_or_validate(
    store: OpenEndedBenchmarkStore,
    *,
    profile: OpenEndedProfile,
    assignments: Sequence[OpenEndedAssignment],
    source_identity: Mapping[str, object],
    selective: bool,
    diagnostic: bool,
) -> dict[str, object]:
    expected = build_manifest(
        registry(),
        profile=profile,
        source_identity=source_identity,
        assignments=assignments,
        selective=selective,
        diagnostic=diagnostic,
    )
    if store.root.joinpath("manifest.json").exists():
        existing = store.load_manifest()
        if existing != expected:
            raise OpenEndedCompositionError("manifest_selection_mismatch")
        return existing
    store.initialize(expected)
    return expected


def run_profile(
    *,
    root: str,
    profile: OpenEndedProfile,
    source_revision: str,
    source_clean: bool,
    source_artifact_digest: str | None,
    case_ids: Sequence[str] | None = None,
    seeds: Sequence[int] | None = None,
) -> dict[str, object]:
    """Freeze a selection, execute every assignment once, and publish cells."""
    if type(profile) is not OpenEndedProfile:
        raise OpenEndedCompositionError("invalid_profile")
    source_identity = source_identity_preflight(
        code_revision=source_revision,
        source_clean=source_clean,
        source_artifact_digest=source_artifact_digest,
    )
    assignments = registry().assignments(
        profile,
        case_ids=tuple(case_ids) if case_ids else None,
        seeds=tuple(seeds) if seeds else None,
    )
    diagnostic = _smoke_mode()
    if diagnostic:
        assignments = tuple(
            replace(assignment, horizon_ticks=2) for assignment in assignments
        )
    selective = bool(case_ids or seeds)
    store = OpenEndedBenchmarkStore(root)
    with store.locked(initialize=True):
        _initialize_or_validate(
            store,
            profile=profile,
            assignments=assignments,
            source_identity=source_identity,
            selective=selective,
            diagnostic=diagnostic or selective,
        )
        completed = 0
        for assignment in assignments:
            cell = _execute_one(store, assignment)
            if cell is not None:
                completed += 1
        summary = store.inspect()
    _LOG.info(
        "open_ended_profile_run_completed root=%s profile=%s assignments=%s cells=%s",
        root,
        profile.value,
        len(assignments),
        completed,
    )
    return summary


def resume_profile(*, root: str) -> dict[str, object]:
    """Resume only missing/interrupted assignments from the frozen selection."""
    store = OpenEndedBenchmarkStore(root)
    with store.locked():
        manifest = store.load_manifest()
        assignments = _manifest_assignments(manifest)
        resumed = 0
        for assignment in assignments:
            cell = store.read_cell(assignment.assignment_id)
            if cell is not None and cell.get("execution_status") in {
                "completed",
                "failed",
            }:
                continue
            if _execute_one(store, assignment) is not None:
                resumed += 1
        summary = store.inspect()
    _LOG.info(
        "open_ended_profile_resumed root=%s resumed=%s cells=%s",
        root,
        resumed,
        summary["cells"],
    )
    return summary


def inspect_profile(*, root: str) -> dict[str, object]:
    store = OpenEndedBenchmarkStore(root)
    with store.locked():
        return store.inspect()


def verify_profile(*, root: str, require_complete: bool = False) -> dict[str, object]:
    store = OpenEndedBenchmarkStore(root)
    with store.locked():
        result = store.verify(require_complete=require_complete)
    return {
        "complete": result["complete"],
        "missing": _object_list(result["missing"]),
        "incomplete": _object_list(result["incomplete"]),
        "cells": _object_len(result["cells"]),
    }


def compare_profile(*, root: str) -> dict[str, object]:
    """Emit a conditional repeated-seed incidence report from retained cells."""
    store = OpenEndedBenchmarkStore(root)
    with store.locked():
        manifest = store.load_manifest()
        assignments = _manifest_assignments(manifest)
        cells: dict[str, dict[str, object]] = {}
        for row in store.list_cells():
            assignment = row.get("assignment")
            if not isinstance(assignment, Mapping):
                continue
            assignment_id = assignment.get("assignment_id")
            if isinstance(assignment_id, str):
                cells[assignment_id] = row
        groups: dict[
            tuple[str, str, str], list[tuple[int, dict[str, object] | None]]
        ] = {}
        for assignment in assignments:
            key = (
                assignment.case_id,
                assignment.variant_id,
                assignment.lane.value,
            )
            groups.setdefault(key, []).append(
                (assignment.seed, cells.get(assignment.assignment_id))
            )
        values: list[dict[str, object]] = []
        exclusions: list[dict[str, object]] = []
        for key, rows in sorted(groups.items()):
            seeds: list[int] = []
            fractions: list[float] = []
            for seed, cell in sorted(rows):
                if cell is None or cell.get("execution_status") != "completed":
                    exclusions.append(
                        {
                            "case_id": key[0],
                            "variant_id": key[1],
                            "lane": key[2],
                            "seed": seed,
                            "reason_code": "cell_unavailable",
                        }
                    )
                    continue
                checks = cell.get("checks")
                if not isinstance(checks, list) or not checks:
                    exclusions.append(
                        {
                            "case_id": key[0],
                            "variant_id": key[1],
                            "lane": key[2],
                            "seed": seed,
                            "reason_code": "check_unavailable",
                        }
                    )
                    continue
                passed = sum(
                    1
                    for check in checks
                    if isinstance(check, Mapping) and check.get("status") == "pass"
                )
                seeds.append(seed)
                fractions.append(passed / len(checks))
            interval = student_t_interval(fractions)
            values.append(
                {
                    "case_id": key[0],
                    "variant_id": key[1],
                    "lane": key[2],
                    "seeds": seeds,
                    "pass_fractions": fractions,
                    "mean": interval.mean,
                    "low": interval.low,
                    "high": interval.high,
                    "status": interval.status,
                }
            )
        profile = OpenEndedProfile(str(manifest.get("profile")))
        report = build_report(
            profile=profile,
            contrast_id=f"case-incidence-{profile.value}",
            seeds=tuple(sorted({seed for key in groups for seed, _ in groups[key]})),
            values=values,
            coverage={
                "assignments": len(assignments),
                "cells": len(cells),
                "excluded": len(exclusions),
            },
            exclusions=exclusions,
        )
        store.publish_report(report)
    _LOG.info(
        "open_ended_profile_compared root=%s groups=%s exclusions=%s",
        root,
        len(values),
        len(exclusions),
    )
    return {
        "contrast_id": report["contrast_id"],
        "values": len(values),
        "exclusions": len(exclusions),
        "artifact_hash": report["artifact_hash"],
    }


__all__ = [
    "OpenEndedCompositionError",
    "compare_profile",
    "inspect_profile",
    "resolve_fixture_config",
    "resume_profile",
    "run_profile",
    "verify_profile",
]
