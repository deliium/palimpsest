"""Authorized read-only research-audit routes."""

from __future__ import annotations

import re
from typing import Final

from fastapi import APIRouter, Depends, Query, Request, Response

from api.dependencies import get_settings
from api.errors import bad_request, not_found, service_unavailable
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from persistence.research_audit_filesystem import (
    FilesystemResearchAuditStore,
    ResearchAuditStoreError,
)
from simulation.research_audit import (
    ResearchAuditSummary,
    ResearchAuditWorkflowKind,
)

router = APIRouter(tags=["research-audit"])
_LOGGER = get_logger("api.routes.research_audit")
_RUN_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_DIGEST_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_LIMIT: Final[int] = 50


def _authorize(request: Request, settings: Settings) -> None:
    require_http_capability(
        request, settings, capability=ApiCapability.SUBJECTIVE_DEBUG
    )


def _store(settings: Settings) -> FilesystemResearchAuditStore:
    root = settings.research_audit_root
    if root is None:
        raise service_unavailable(code="research_audit_disabled")
    return FilesystemResearchAuditStore(root)


def _summary(row: ResearchAuditSummary) -> dict[str, object]:
    return {
        "run_id": row.run_id,
        "workflow_kind": row.workflow_kind.value,
        "experiment_id": row.experiment_id,
        "native_execution_id": row.native_execution_id,
        "unit_id": row.unit_id,
        "unit_state": row.unit_state.value,
        "roster_status": row.roster_status.value,
        "attempt_count": row.attempt_count,
        "outcome": None if row.outcome is None else row.outcome.value,
        "finality": None if row.finality is None else row.finality.value,
        "coverage": row.coverage,
        "start_digest": row.start_digest,
        "latest_report_digest": row.latest_report_digest,
    }


def _run_id(run_id: str) -> str:
    if _RUN_RE.fullmatch(run_id) is None:
        raise bad_request(code="invalid_research_audit_query")
    return run_id


@router.get("/v1/simulations/{run_id}/research/audit")
async def get_run_research_audit(
    run_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    digest: str | None = Query(default=None),
    limit: int = Query(default=_LIMIT, ge=1, le=_LIMIT),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    if digest is not None and _DIGEST_RE.fullmatch(digest) is None:
        raise bad_request(code="invalid_research_audit_query")
    try:
        rows = _store(settings).list_for_run(_run_id(run_id))
    except ResearchAuditStoreError:
        raise service_unavailable(code="research_audit_corrupt") from None
    if digest is not None:
        rows = tuple(
            row
            for row in rows
            if row.start_digest == digest
            or row.latest_report_digest == digest
            or row.latest_disposition_digest == digest
        )
    _LOGGER.debug("research_audit_read run_id=%s rows=%s", run_id, len(rows[:limit]))
    return {
        "run_id": run_id,
        "rows": [_summary(row) for row in rows[:limit]],
    }


@router.get("/v1/research/experiments")
async def list_research_experiments(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    try:
        store = _store(settings)
        experiment_ids = store.list_experiments()
        experiments = []
        for experiment_id in experiment_ids:
            rows = store.read_experiment(experiment_id)
            experiments.append(
                {
                    "experiment_id": experiment_id,
                    "units": len(rows),
                    "workflow_kinds": sorted({row.workflow_kind.value for row in rows}),
                    "executions": len({row.native_execution_id for row in rows}),
                    "execution_rows": [
                        {
                            "workflow_kind": kind,
                            "native_execution_id": execution_id,
                            "units": sum(
                                1
                                for row in rows
                                if row.workflow_kind.value == kind
                                and row.native_execution_id == execution_id
                            ),
                        }
                        for kind, execution_id in sorted(
                            {
                                (row.workflow_kind.value, row.native_execution_id)
                                for row in rows
                            }
                        )[:50]
                    ],
                }
            )
    except ResearchAuditStoreError:
        raise service_unavailable(code="research_audit_corrupt") from None
    return {"experiments": experiments}


@router.get("/v1/research/experiments/{workflow_kind}/{experiment_id}/{execution_id}")
async def get_research_experiment(
    workflow_kind: str,
    experiment_id: str,
    execution_id: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    report_digest: str | None = Query(default=None),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    if report_digest is not None and _DIGEST_RE.fullmatch(report_digest) is None:
        raise bad_request(code="invalid_research_audit_query")
    try:
        kind = ResearchAuditWorkflowKind(workflow_kind)
    except ValueError:
        raise bad_request(code="invalid_research_audit_query") from None
    try:
        rows = _store(settings).read_experiment(experiment_id)
    except ResearchAuditStoreError:
        raise service_unavailable(code="research_audit_corrupt") from None
    selected = tuple(
        row
        for row in rows
        if row.workflow_kind is kind
        and row.native_execution_id == execution_id
        and (report_digest is None or row.latest_report_digest == report_digest)
    )
    if not selected:
        raise not_found(code="research_audit_not_found")
    return {
        "workflow_kind": kind.value,
        "experiment_id": experiment_id,
        "native_execution_id": execution_id,
        "rows": [_summary(row) for row in selected[:50]],
    }
