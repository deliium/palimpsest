"""Authorized read-only detached research-report routes."""

from __future__ import annotations

import json
import re
from typing import Final

from fastapi import APIRouter, Depends, Query, Request, Response

from api.dependencies import get_settings
from api.errors import bad_request, not_found, service_unavailable
from api.security import ApiCapability, require_http_capability
from infrastructure.logging import get_logger
from infrastructure.settings import Settings
from persistence.research_report_filesystem import (
    FilesystemResearchReportReader,
    ResearchReportStoreError,
)
from simulation.research_report_views import (
    ResearchReportFamily,
    ResearchReportViewError,
    encode_research_report_view,
)

router = APIRouter(tags=["research-reports"])
_LOGGER = get_logger("api.routes.research_reports")
_REVISION_RE: Final[re.Pattern[str]] = re.compile(r"^[a-f0-9]{64}$")
_LIMIT: Final[int] = 50
_BUDGET: Final[int] = 256 * 1024


def _authorize(request: Request, settings: Settings) -> None:
    require_http_capability(
        request, settings, capability=ApiCapability.SUBJECTIVE_DEBUG
    )


def _reader(settings: Settings) -> FilesystemResearchReportReader:
    if settings.research_report_root is None:
        raise service_unavailable(code="research_reports_disabled")
    return FilesystemResearchReportReader(settings.research_report_root)


def _document(view: object) -> dict[str, object]:
    encoded = encode_research_report_view(view)  # type: ignore[arg-type]
    document = json.loads(encoded.decode("utf-8"))
    if type(document) is not dict:
        raise service_unavailable(code="research_reports_corrupt")
    return document


@router.get("/v1/simulations/{run_id}/research/reports/{family}")
async def get_research_report(
    run_id: str,
    family: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    revision: str | None = Query(default=None),
    section: str | None = Query(default=None),
    limit: int = Query(default=_LIMIT, ge=1, le=_LIMIT),
) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    _authorize(request, settings)
    try:
        family_value = ResearchReportFamily(family)
    except ValueError:
        raise bad_request(code="invalid_research_report_query") from None
    if revision is not None and _REVISION_RE.fullmatch(revision) is None:
        raise bad_request(code="invalid_research_report_query")
    try:
        view = _reader(settings).read(run_id, family_value, revision=revision)
    except ResearchReportStoreError:
        raise service_unavailable(code="research_reports_corrupt") from None
    except ResearchReportViewError:
        raise service_unavailable(code="research_reports_corrupt") from None
    if view is None:
        raise not_found(code="research_report_not_published")
    document = _document(view)
    sections = document.get("sections")
    if type(sections) is not list:
        raise service_unavailable(code="research_reports_corrupt")
    if section is not None:
        selected = [
            item
            for item in sections
            if type(item) is dict and item.get("section_id") == section
        ]
        if not selected:
            raise not_found(code="research_report_section_not_found")
        sections = selected
    trimmed: list[dict[str, object]] = []
    for item in sections:
        if type(item) is not dict:
            continue
        rows = item.get("rows")
        if type(rows) is list:
            item = dict(item)
            item["rows"] = rows[:limit]
            item["rows_truncated"] = len(rows) > limit
        trimmed.append(item)
    document["sections"] = trimmed
    encoded = json.dumps(
        document, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    if len(encoded) > _BUDGET:
        raise service_unavailable(code="research_report_too_large")
    _LOGGER.debug(
        "research_report_read run_id=%s family=%s revision_prefix=%s",
        run_id,
        family_value.value,
        view.revision[:12],
    )
    return document
