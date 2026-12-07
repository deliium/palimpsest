"""Opt-in programmatic producer for the institution-explorer sidecar."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

from experiments.diplomacy_harvest import build_completed_run_diplomacy_harvest
from experiments.dispute_harvest import build_completed_run_dispute_harvest
from experiments.formal_rule_harvest import build_completed_run_formal_rule_harvest
from experiments.observer_institutions_publication import (
    build_observer_institutions_publication,
)
from experiments.organization_harvest import (
    build_completed_run_organization_harvest,
)
from experiments.organization_publication import build_organization_harvest_result
from persistence.observer_institutions_filesystem import create_institution_writer
from simulation.clock import Tick
from simulation.models import RunId
from simulation.observer_institutions_codec import (
    encode_institutions_publication,
    institutions_publication_digest,
)
from simulation.organization_lineage_models import OrganizationLineageSnapshot
from simulation.persistence import TickJournalRepository
from simulation.research_audit import ResearchAuditWorkflowKind
from simulation.runner_models import SimulationRunnerResult

__all__ = [
    "InstitutionProducerOptions",
    "publish_observer_institutions",
]

_LOG: Final[logging.Logger] = logging.getLogger(
    "research_runner.observer_institutions_composition"
)

_INCOMPLETE_STOP_CODES: Final[frozenset[str]] = frozenset(
    {
        "cancelled",
        "cognition_failure",
        "authority_failure",
        "finalization_recovery_required",
        "experiment_criterion_failure",
        "historical_artifact_failure",
    }
)
_MAX_EVENTS: Final[int] = 2_000
_AUDIT_EXPERIMENT_ID: Final[str] = "observer_institutions@1"
_AUDIT_METHOD_ID: Final[str] = "observer-institutions"
_AUDIT_FIXTURE_ID: Final[str] = "observer-institutions"


@dataclass(frozen=True, slots=True)
class InstitutionProducerOptions:
    root: Path | None

    @property
    def enabled(self) -> bool:
        return self.root is not None


def _stop_code(result: SimulationRunnerResult) -> str:
    value = getattr(result.stop_reason, "value", result.stop_reason)
    return value if type(value) is str else ""


async def _verify_terminal(
    runner_result: SimulationRunnerResult,
    journal: TickJournalRepository,
) -> tuple[str, int, str] | None:
    """Return ``(run_id, boundary, predecessor_commit_hash)`` when proved."""

    if type(runner_result) is not SimulationRunnerResult:
        return None
    if _stop_code(runner_result) in _INCOMPLETE_STOP_CODES:
        return None
    if not runner_result.finalized_tick_receipts:
        return None
    receipt = runner_result.finalized_tick_receipts[-1]
    boundary = receipt.resulting_tick
    run_id = runner_result.run_id.value
    if runner_result.ticks_committed != boundary:
        return None
    if runner_result.objective_state_hash != receipt.objective_state_hash:
        return None
    commit = await journal.get_tick_commit(RunId(run_id), Tick(boundary - 1))
    if commit is None:
        return None
    if (
        commit.run_id.value != run_id
        or commit.tick.value != boundary - 1
        or commit.resulting_tick.value != boundary
        or commit.base_revision.value != receipt.base_revision
        or commit.resulting_revision.value != receipt.resulting_revision
        or commit.event_count != receipt.event_count
    ):
        return None
    _LOG.debug(
        "observer_institutions_terminal_verified run_id=%s boundary=%s",
        run_id,
        boundary,
    )
    return run_id, boundary, commit.commit_hash.value


async def _bounded_events(
    journal: TickJournalRepository,
    run_id: str,
    boundary: int,
) -> tuple[object, ...]:
    """Read one bounded page of committed events; incomplete pages stay empty."""

    events = await journal.list_events(
        RunId(run_id),
        from_tick=Tick(0),
        to_tick=Tick(boundary - 1),
        limit=_MAX_EVENTS,
        offset=0,
    )
    if len(events) >= _MAX_EVENTS:
        _LOG.warning(
            "observer_institutions_event_scan_truncated run_id=%s boundary=%s",
            run_id,
            boundary,
        )
        return ()
    return tuple(events)


def _verified_lineage_snapshot(
    capture: object | None,
    *,
    runner_result: SimulationRunnerResult,
    run_id: str,
    boundary: int,
) -> OrganizationLineageSnapshot | None:
    """Return the capture snapshot only for this exact result and boundary."""

    if capture is None:
        return None
    if type(capture).__name__ != "OrganizationLineageCaptureResult":
        return None
    typed = cast(Any, capture)
    if typed.result is not runner_result:
        return None
    snapshot = typed.snapshot
    if snapshot is None:
        return None
    if snapshot.run_id != run_id or snapshot.last_covered_boundary != boundary:
        return None
    return cast(OrganizationLineageSnapshot, snapshot)


async def publish_observer_institutions(
    runner_result: SimulationRunnerResult,
    journal: TickJournalRepository,
    options: InstitutionProducerOptions,
    *,
    entity_to_agent: dict[str, str] | None = None,
    organization_lineage: object | None = None,
    audit_writer: object | None = None,
) -> dict[str, object]:
    """Publish one exact finalized boundary; never mutate the run result."""

    if not options.enabled:
        return {"status": "disabled", "reason": "observer_institutions_disabled"}
    try:
        verified = await _verify_terminal(runner_result, journal)
        if verified is None:
            return {
                "status": "unavailable",
                "reason": "observer_institutions_terminal_proof",
            }
        run_id, boundary, predecessor = verified
        lineage_snapshot = _verified_lineage_snapshot(
            organization_lineage,
            runner_result=runner_result,
            run_id=run_id,
            boundary=boundary,
        )
        if organization_lineage is not None and lineage_snapshot is None:
            return {
                "status": "unavailable",
                "reason": "observer_institutions_lineage_proof",
            }
        events = await _bounded_events(journal, run_id, boundary)
        organization_harvest = build_completed_run_organization_harvest(
            runner_result,
            run_id=run_id,
            input_revision=predecessor,
            generated_tick=boundary,
        )
        native = build_organization_harvest_result(organization_harvest)
        dispute_rows = None
        if getattr(runner_result, "dispute_ledgers", ()):
            dispute_rows = build_completed_run_dispute_harvest(
                runner_result,
                run_id=run_id,
                input_revision=predecessor,
                generated_tick=boundary,
                entity_to_agent=entity_to_agent,
            ).rows
        formal_rule_rows = None
        if getattr(runner_result, "formal_rule_ledgers", ()):
            formal_rule_rows = build_completed_run_formal_rule_harvest(
                runner_result,
                run_id=run_id,
                input_revision=predecessor,
                generated_tick=boundary,
            ).rows
        diplomacy_rows = None
        if getattr(runner_result, "diplomacy_ledgers", ()):
            diplomacy_rows = build_completed_run_diplomacy_harvest(
                runner_result,
                committed_events=events,
                entity_to_agent=entity_to_agent,
            ).rows
        publication = build_observer_institutions_publication(
            run_id=run_id,
            boundary=boundary,
            predecessor_publication_hash=predecessor,
            organization_snapshot=native.snapshot,
            owner_rows=organization_harvest.owner_rows,
            window_ticks=organization_harvest.window_ticks,
            assignment=organization_harvest.assignment,
            source_digests={
                "organization": native.snapshot_digest,
            },
            dispute_rows=dispute_rows,
            formal_rule_rows=formal_rule_rows,
            diplomacy_rows=diplomacy_rows,
            organization_lineage_snapshot=lineage_snapshot,
            committed_events=events,
        )
        assert options.root is not None
        create_institution_writer(options.root).publish(publication)
        if audit_writer is not None:
            payload = encode_institutions_publication(publication)
            digest = institutions_publication_digest(publication)
            start = audit_writer.begin_detached(  # type: ignore[attr-defined]
                run_id=run_id,
                experiment_id=_AUDIT_EXPERIMENT_ID,
                native_execution_id=f"{run_id}:{boundary}",
                unit_id="report",
                workflow_kind=ResearchAuditWorkflowKind.GROUPED,
                fixture_id=_AUDIT_FIXTURE_ID,
            )
            audit_writer.publish_report(  # type: ignore[attr-defined]
                start,
                native_input_digest=predecessor,
                native_terminal_digest=digest,
                dataset_schema=publication.schema_version,
                dataset_digest=digest,
                dataset_payload=payload,
                report_digest=digest,
                report_payload=payload,
                method_id=_AUDIT_METHOD_ID,
                method_version="1",
                coverage="complete",
            )
        _LOG.info(
            "observer_institutions_published run_id=%s boundary=%s rows=%s",
            run_id,
            boundary,
            len(publication.rows),
        )
        return {
            "status": "published",
            "run_id": run_id,
            "boundary": boundary,
            "revision": publication.client_revision,
            "rows": len(publication.rows),
        }
    except (ValueError, OSError) as exc:
        _LOG.warning(
            "observer_institutions_publish_failed reason=%s",
            type(exc).__name__,
        )
        return {
            "status": "failed",
            "reason": "observer_institutions_publication_failed",
            "published": False,
        }
