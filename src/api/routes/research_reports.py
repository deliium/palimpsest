"""Authorized read-only detached research-report routes."""

from __future__ import annotations

import json
import re
from typing import Final

from fastapi import APIRouter, Depends, Query, Request, Response

from api.dependencies import get_settings
from api.errors import bad_request, not_found, service_unavailable
from api.research_reports_cursor import (
    ResearchReportCursorCodec,
    ResearchReportCursorError,
)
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


def _cursor_codec(settings: Settings) -> ResearchReportCursorCodec:
    key = settings.research_cursor_key
    if key is None:
        raise service_unavailable(code="research_cursor_key_missing")
    return ResearchReportCursorCodec(key.get_secret_value().encode("utf-8"))


def _paginate_rows(
    rows: list[dict[str, object]],
    *,
    limit: int,
    after_key: str | None,
) -> tuple[list[dict[str, object]], str | None]:
    if after_key is None:
        page = rows[:limit]
        return page, (
            str(page[-1]["row_id"]) if len(rows) > limit and page else None
        )
    index = next(
        (
            position
            for position, row in enumerate(rows)
            if row.get("row_id") == after_key
        ),
        None,
    )
    if index is None:
        raise bad_request(code="invalid_research_report_query")
    page = rows[index + 1 : index + 1 + limit]
    return page, (
        str(page[-1]["row_id"])
        if index + 1 + limit < len(rows) and page
        else None
    )


@router.get("/v1/simulations/{run_id}/research/reports/{family}")
async def get_research_report(
    run_id: str,
    family: str,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
    revision: str | None = Query(default=None),
    section: str | None = Query(default=None),
    cursor: str | None = Query(default=None, max_length=4096),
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
    after_key: str | None = None
    if cursor is not None:
        if section is None:
            raise bad_request(code="invalid_research_report_query")
        scope: dict[str, object] = {
            "run_id": run_id,
            "family": family_value.value,
            "revision": view.revision,
            "section": section,
        }
        try:
            after_key = _cursor_codec(settings).decode(cursor, scope=scope)
        except ResearchReportCursorError as exc:
            raise bad_request(code=exc.reason_code) from None
    trimmed: list[dict[str, object]] = []
    next_cursor: str | None = None
    for item in sections:
        if type(item) is not dict:
            continue
        raw_rows = item.get("rows")
        if type(raw_rows) is list:
            rows = [row for row in raw_rows if type(row) is dict]
            page, page_cursor = _paginate_rows(
                rows, limit=limit, after_key=after_key
            )
            item = dict(item)
            item["rows"] = page
            item["rows_truncated"] = page_cursor is not None
            trimmed.append(item)
            if page_cursor is not None and section is not None:
                scope = {
                    "run_id": run_id,
                    "family": family_value.value,
                    "revision": view.revision,
                    "section": section,
                }
                next_cursor = _cursor_codec(settings).encode(
                    scope, after_key=page_cursor
                )
        else:
            trimmed.append(item)
    document["sections"] = trimmed
    document["next_cursor"] = next_cursor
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
