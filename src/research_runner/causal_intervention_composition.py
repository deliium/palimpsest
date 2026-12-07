"""Freeze, execute, resume, and compare V4-65 causal studies."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final, cast

from experiments.causal_intervention_design import (
    CausalInterventionManifest,
    PreparedCausalStudy,
    decode_causal_spec,
    freeze_causal_study,
)
from experiments.causal_intervention_presets import (
    get_causal_preset,
    list_causal_presets,
    prepare_causal_design,
)
from experiments.causal_intervention_report import (
    CausalAssignmentOutcome,
    CausalTerminalEvidence,
    build_causal_report,
    evaluate_endpoint,
)
from experiments.causal_intervention_runner import (
    CausalExecutionContext,
    CausalExecutionSummary,
    CausalInterventionBatchRunner,
)
from research_runner.causal_intervention_store import (
    CausalStoreIntegrityError,
    CausalStudyStore,
)
from research_runner.statistical_experiment_composition import (
    resolve_statistical_provenance,
)
from simulation.journal import decode_persistence
from simulation.persistence import WorldSnapshot
from simulation.replay import replay_detached_suffix

__all__ = [
    "compare_causal_study",
    "freeze_causal_payload",
    "inspect_causal_study",
    "presets_document",
    "resume_causal_study",
    "run_causal_study",
    "study_root",
    "verify_causal_study",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.causal_intervention_composition"
)


def study_root(artifact_root: Path | str, ensemble_id: str) -> Path:
    return Path(artifact_root) / ensemble_id


def freeze_causal_payload(
    payload: bytes | str, *, code_revision: str | None = None
) -> PreparedCausalStudy:
    spec = decode_causal_spec(payload)
    preset = get_causal_preset(spec.preset_id)
    provenance = resolve_statistical_provenance(code_revision=code_revision)
    return freeze_causal_study(spec, provenance, prepare_causal_design(preset, 0))


def presets_document() -> list[dict[str, object]]:
    return [preset.to_document() for preset in list_causal_presets()]


def _merge_outcomes(
    existing: list[CausalAssignmentOutcome],
    fresh: list[CausalAssignmentOutcome],
) -> list[CausalAssignmentOutcome]:
    by_id = {row.assignment_id: row for row in existing}
    for row in fresh:
        by_id[row.assignment_id] = row
    return list(by_id.values())


def _execute(
    store: CausalStudyStore,
    manifest: CausalInterventionManifest,
    *,
    resume: bool,
) -> list[CausalAssignmentOutcome]:
    with store.locked(initialize=not resume):
        if resume:
            manifest = store.load_manifest_unlocked()
        else:
            store.initialize_unlocked(manifest)
        existing = store.read_outcomes_unlocked(manifest)
        present = {row.assignment_id for row in existing}
        missing = frozenset(
            row.assignment_id
            for row in manifest.roster
            if row.assignment_id not in present
        )
        if not missing:
            return existing
        summary = _run_sync(
            manifest,
            assignment_filter=missing,
            on_prefix=store.write_prefix_unlocked,
        )
        fresh = list(summary.outcomes)
        for prefix in summary.prefixes:
            for branch in prefix.branches:
                store.write_branch_unlocked(branch)
        return _merge_outcomes(existing, fresh)


def _run_sync(
    manifest: CausalInterventionManifest,
    *,
    assignment_filter: frozenset[str] | None = None,
    on_prefix: object | None = None,
) -> CausalExecutionSummary:
    import asyncio

    async def _run() -> CausalExecutionSummary:
        return await CausalInterventionBatchRunner().run(
            manifest,
            CausalExecutionContext(
                assignment_filter=assignment_filter,
                on_prefix=on_prefix,  # type: ignore[arg-type]
            ),
        )

    return asyncio.run(_run())


def run_causal_study(
    prepared: PreparedCausalStudy,
    *,
    artifact_root: Path | str,
) -> tuple[str, dict[str, object]]:
    manifest = prepared.manifest
    store = CausalStudyStore(study_root(artifact_root, manifest.ensemble_digest))
    outcomes = _execute(store, manifest, resume=False)
    report = build_causal_report(manifest, outcomes)
    with store.locked():
        digest = store.write_report_unlocked(report)
    _LOG.info(
        "causal_study_completed ensemble_digest_prefix=%s report_digest_prefix=%s",
        manifest.ensemble_digest[:12],
        digest[:12],
    )
    return digest, report


def resume_causal_study(
    *,
    artifact_root: Path | str,
    ensemble_id: str,
) -> tuple[str, dict[str, object]]:
    store = CausalStudyStore(study_root(artifact_root, ensemble_id))
    with store.locked():
        manifest = store.load_manifest_unlocked()
    outcomes = _execute(store, manifest, resume=True)
    report = build_causal_report(manifest, outcomes)
    with store.locked():
        digest = store.write_report_unlocked(report)
    return digest, report


def compare_causal_study(
    *,
    artifact_root: Path | str,
    ensemble_id: str,
    audit_writer: object | None = None,
) -> tuple[str, dict[str, object]]:
    store = CausalStudyStore(study_root(artifact_root, ensemble_id))
    with store.locked():
        manifest = store.load_manifest_unlocked()
        outcomes = store.read_outcomes_unlocked(manifest)
        report = build_causal_report(manifest, outcomes)
        digest = store.write_report_unlocked(report)
        if audit_writer is not None:
            from simulation.research_audit import ResearchAuditWorkflowKind

            report_bytes = json.dumps(
                report,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
                allow_nan=False,
            ).encode("utf-8")
            report_digest = hashlib.sha256(report_bytes).hexdigest()
            start = audit_writer.begin_detached(  # type: ignore[attr-defined]
                run_id=f"causal:{hashlib.sha256(ensemble_id.encode()).hexdigest()[:48]}",
                experiment_id="causal_interventions@1",
                native_execution_id=manifest.ensemble_digest,
                unit_id="report",
                workflow_kind=ResearchAuditWorkflowKind.CAUSAL_INTERVENTION,
                fixture_id="causal-study",
            )
            audit_writer.publish_report(  # type: ignore[attr-defined]
                start,
                native_input_digest=manifest.ensemble_digest,
                native_terminal_digest=digest,
                dataset_schema="causal-report-v1",
                dataset_digest=report_digest,
                dataset_payload=report_bytes,
                report_digest=report_digest,
                report_payload=report_bytes,
                method_id="causal-interventions",
                method_version="1",
                coverage="complete",
            )
    return digest, report


def _terminal_from_replayed(
    state: object, *, targets: Mapping[str, str], horizon: int
) -> CausalTerminalEvidence:
    from experiments.causal_intervention_report import CausalTerminalEvidence
    from simulation.actions import EntityId

    artifacts_state = cast(Any, state).artifacts
    infrastructure_state = cast(Any, state).infrastructure or {}
    repositories_state = cast(Any, state).repositories
    artifacts: dict[str, tuple[tuple[str, ...], str]] = {}
    for alias in ("record-source", "technology-source"):
        artifact_id = targets.get(alias)
        if artifact_id is None:
            continue
        artifact = artifacts_state.get(EntityId(artifact_id))
        if artifact is None:
            continue
        artifacts[artifact_id] = (
            tuple(artifact.content.marks),
            artifact.integrity.value,
        )
    infrastructure: dict[str, tuple[str | None, str | None, str]] = {}
    asset_id = targets.get("road-asset")
    if asset_id is not None:
        asset = infrastructure_state.get(EntityId(asset_id))
        if asset is not None:
            infrastructure[asset_id] = (
                asset.location_id.value,
                (
                    None
                    if asset.endpoint_location_id is None
                    else asset.endpoint_location_id.value
                ),
                asset.status.value,
            )
    repositories: dict[str, int] = {}
    repository_id = targets.get("archive-main")
    if repository_id is not None:
        repository = repositories_state.get(EntityId(repository_id))
        if repository is not None:
            repositories[repository_id] = len(repository.member_artifact_ids)
    revision = cast(Any, state).revision.value
    return CausalTerminalEvidence(
        tick=horizon,
        revision=revision,
        artifacts=artifacts,
        infrastructure=infrastructure,
        repositories=repositories,
    )


def verify_causal_study(
    *,
    artifact_root: Path | str,
    ensemble_id: str,
) -> dict[str, object]:
    store = CausalStudyStore(study_root(artifact_root, ensemble_id))
    with store.locked():
        manifest = store.load_manifest_unlocked()
        branches = store.read_branches_unlocked(manifest)
        if len(branches) != len(manifest.roster):
            raise CausalStoreIntegrityError("assignment_coverage_incomplete")
        for row in manifest.roster:
            branch = branches[row.assignment_id]
            boundary = branch.boundary
            if boundary is None:
                raise CausalStoreIntegrityError("boundary_missing")
            if (
                boundary.parent_run_id != row.parent_run_id
                or boundary.child_run_id != row.child_run_id
                or boundary.arm_id != row.arm_id
                or boundary.seed != row.seed
                or boundary.fork_tick != manifest.descriptor.fork_tick
                or boundary.source_prefix_digest != boundary.child_pre_boundary_digest
            ):
                raise CausalStoreIntegrityError("boundary_identity_mismatch")
            prefix = store.read_prefix_unlocked(manifest, row)
            if prefix is None:
                raise CausalStoreIntegrityError("prefix_missing")
            if (
                boundary.source_prefix_digest != prefix.prefix_objective_digest
                or boundary.checkpoint_digest != prefix.checkpoint_digest
            ):
                raise CausalStoreIntegrityError("prefix_digest_mismatch")
            if branch.status != "completed":
                continue
            if branch.terminal is None or branch.endpoint is None:
                raise CausalStoreIntegrityError("endpoint_missing")
            base_snapshot = decode_persistence(
                branch.base_snapshot_bytes, WorldSnapshot
            )
            if type(base_snapshot) is not WorldSnapshot:
                raise CausalStoreIntegrityError("base_snapshot_invalid")
            replayed = replay_detached_suffix(base_snapshot, branch.events)
            replayed_terminal = _terminal_from_replayed(
                replayed,
                targets=prefix.targets,
                horizon=manifest.descriptor.horizon,
            )
            if (
                replayed_terminal.revision != branch.terminal.revision
                or replayed_terminal.artifacts != branch.terminal.artifacts
                or replayed_terminal.infrastructure != branch.terminal.infrastructure
                or replayed_terminal.repositories != branch.terminal.repositories
            ):
                raise CausalStoreIntegrityError("suffix_replay_mismatch")
            recomputed = evaluate_endpoint(
                manifest=manifest,
                targets=prefix.targets,
                events=branch.events,
                terminal=branch.terminal,
            )
            if (
                recomputed.endpoint_id != branch.endpoint.endpoint_id
                or recomputed.method != branch.endpoint.method
                or recomputed.value != branch.endpoint.value
                or recomputed.coverage != branch.endpoint.coverage
            ):
                raise CausalStoreIntegrityError("endpoint_mismatch")
        return {
            "ensemble_digest": manifest.ensemble_digest,
            "verified_assignments": len(branches),
            "status": "verified",
        }


def inspect_causal_study(
    *,
    artifact_root: Path | str,
    ensemble_id: str,
) -> dict[str, object]:
    store = CausalStudyStore(study_root(artifact_root, ensemble_id))
    with store.locked():
        manifest = store.load_manifest_unlocked()
        outcomes = store.read_outcomes_unlocked(manifest)
        present = {row.assignment_id for row in outcomes}
        return {
            "ensemble_digest": manifest.ensemble_digest,
            "preset": manifest.descriptor.to_document(),
            "planned_assignments": [row.to_document() for row in manifest.roster],
            "terminal_assignments": [row.to_document() for row in outcomes],
            "missing_assignment_ids": sorted(
                row.assignment_id
                for row in manifest.roster
                if row.assignment_id not in present
            ),
        }
