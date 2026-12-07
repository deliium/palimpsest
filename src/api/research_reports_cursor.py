"""Purpose-bound HMAC cursors for research-report rows."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from collections.abc import Callable
from typing import Final

__all__ = [
    "RESEARCH_REPORT_CURSOR_PURPOSE",
    "ResearchReportCursorCodec",
    "ResearchReportCursorError",
]

RESEARCH_REPORT_CURSOR_PURPOSE: Final[str] = "research-report-page-v1"
_MIN_KEY_BYTES: Final[int] = 32


class ResearchReportCursorError(ValueError):
    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def _b64encode(payload: bytes) -> str:
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


class ResearchReportCursorCodec:
    """Signs a bounded continuation for one report/section/revision."""

    __slots__ = ("_key", "_now", "_ttl")

    def __init__(
        self,
        key: bytes,
        *,
        now: Callable[[], float] | None = None,
        ttl_seconds: int = 900,
    ) -> None:
        if not isinstance(key, bytes) or len(key) < _MIN_KEY_BYTES:
            raise ValueError("cursor key must be at least 32 bytes")
        if not isinstance(ttl_seconds, int) or ttl_seconds < 1:
            raise ValueError("invalid cursor TTL")
        self._key = key
        self._now = now or time.time
        self._ttl = ttl_seconds

    def _sign(self, payload: bytes) -> str:
        return hmac.new(self._key, payload, hashlib.sha256).hexdigest()

    def encode(self, scope: dict[str, object], *, after_key: str) -> str:
        payload = {
            "purpose": RESEARCH_REPORT_CURSOR_PURPOSE,
            "scope": scope,
            "after_key": after_key,
            "expires_at": int(self._now()) + self._ttl,
        }
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return f"{_b64encode(body)}.{self._sign(body)}"

    def decode(self, token: str, *, scope: dict[str, object]) -> str:
        try:
            encoded, signature = token.split(".", 1)
            body = _b64decode(encoded)
        except (ValueError, binascii.Error) as exc:
            raise ResearchReportCursorError("research_report_cursor_invalid") from exc
        if not hmac.compare_digest(signature, self._sign(body)):
            raise ResearchReportCursorError("research_report_cursor_invalid")
        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise ResearchReportCursorError("research_report_cursor_invalid") from exc
        if (
            type(payload) is not dict
            or payload.get("purpose") != RESEARCH_REPORT_CURSOR_PURPOSE
            or type(payload.get("after_key")) is not str
        ):
            raise ResearchReportCursorError("research_report_cursor_invalid")
        try:
            expires_at = int(payload.get("expires_at", 0))
        except (TypeError, ValueError) as exc:
            raise ResearchReportCursorError("research_report_cursor_invalid") from exc
        if expires_at <= int(self._now()):
            raise ResearchReportCursorError("research_report_cursor_expired")
        if payload.get("scope") != scope:
            raise ResearchReportCursorError("research_report_cursor_scope_mismatch")
        return str(payload["after_key"])
