"""Purpose-bound HMAC cursors for civilization-analytics reads."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Final

__all__ = [
    "CIVILIZATION_ANALYTICS_CURSOR_PURPOSES",
    "CIVILIZATION_ANALYTICS_CURSOR_TTL_SECONDS",
    "CivilizationAnalyticsCursor",
    "CivilizationAnalyticsCursorCodec",
    "CivilizationAnalyticsCursorError",
]

CIVILIZATION_ANALYTICS_CURSOR_TTL_SECONDS: Final[int] = 900
CIVILIZATION_ANALYTICS_CURSOR_PURPOSES: Final[frozenset[str]] = frozenset(
    {
        "civilization_analytics_windows",
        "civilization_analytics_candidates",
        "civilization_analytics_history",
        "civilization_analytics_transitions",
    }
)
_MIN_KEY_BYTES: Final[int] = 32


class CivilizationAnalyticsCursorError(ValueError):
    """Cursor failure carrying only a stable reason code."""

    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def _b64encode(payload: bytes) -> str:
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


@dataclass(frozen=True, slots=True)
class CivilizationAnalyticsCursor:
    purpose: str
    run_id: str
    snapshot_digest: str
    offset: int
    limit: int
    query_fingerprint: str


class CivilizationAnalyticsCursorCodec:
    """Sign and verify cursors bound to digest, purpose, filter, and offset."""

    __slots__ = ("_key", "_now", "_ttl")

    def __init__(
        self,
        key: bytes,
        *,
        now: Callable[[], float] | None = None,
        ttl_seconds: int = CIVILIZATION_ANALYTICS_CURSOR_TTL_SECONDS,
    ) -> None:
        if not isinstance(key, bytes) or len(key) < _MIN_KEY_BYTES:
            raise ValueError("cursor key must be at least 32 bytes")
        if not isinstance(ttl_seconds, int) or ttl_seconds < 1:
            raise ValueError("invalid cursor TTL")
        self._key = key
        self._now = now or time.time
        self._ttl = ttl_seconds

    @classmethod
    def from_secret(
        cls, secret: bytes | None = None, *, now: Callable[[], float] | None = None
    ) -> CivilizationAnalyticsCursorCodec:
        return cls(secret or secrets.token_bytes(_MIN_KEY_BYTES), now=now)

    def _sign(self, payload: bytes) -> str:
        return hmac.new(self._key, payload, hashlib.sha256).hexdigest()

    def encode(
        self,
        *,
        purpose: str,
        run_id: str,
        snapshot_digest: str,
        offset: int,
        limit: int,
        query_fingerprint: str,
    ) -> str:
        if purpose not in CIVILIZATION_ANALYTICS_CURSOR_PURPOSES:
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            )
        body = {
            "p": purpose,
            "r": run_id,
            "d": snapshot_digest,
            "o": offset,
            "l": limit,
            "f": query_fingerprint,
            "e": int(self._now()) + self._ttl,
        }
        payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        return f"{_b64encode(payload)}.{self._sign(payload)}"

    def decode(
        self, token: str, *, purpose: str
    ) -> CivilizationAnalyticsCursor:
        if purpose not in CIVILIZATION_ANALYTICS_CURSOR_PURPOSES:
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            )
        if not isinstance(token, str) or token.count(".") != 1:
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            )
        encoded, signature = token.split(".", 1)
        try:
            payload = _b64decode(encoded)
        except (ValueError, binascii.Error) as exc:
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            ) from exc
        if not hmac.compare_digest(signature, self._sign(payload)):
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            )
        try:
            data = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            ) from exc
        if not isinstance(data, Mapping) or data.get("p") != purpose:
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            )
        expires = data.get("e")
        if not isinstance(expires, int):
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            )
        if expires < int(self._now()):
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_expired"
            )
        try:
            cursor = CivilizationAnalyticsCursor(
                purpose=str(data["p"]),
                run_id=str(data["r"]),
                snapshot_digest=str(data["d"]),
                offset=int(data["o"]),
                limit=int(data["l"]),
                query_fingerprint=str(data["f"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            ) from exc
        if cursor.offset < 0 or not 1 <= cursor.limit <= 50:
            raise CivilizationAnalyticsCursorError(
                "civilization_analytics_cursor_invalid"
            )
        return cursor
