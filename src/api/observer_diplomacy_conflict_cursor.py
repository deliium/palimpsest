"""Purpose-bound HMAC cursors for the diplomacy/conflict sidecar."""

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
    "OBSERVER_DIPLOMACY_CONFLICT_CURSOR_TTL_SECONDS",
    "ObserverDiplomacyConflictCursorCodec",
    "ObserverDiplomacyConflictCursorError",
]

OBSERVER_DIPLOMACY_CONFLICT_CURSOR_TTL_SECONDS: Final[int] = 900
_MIN_KEY_BYTES: Final[int] = 32


class ObserverDiplomacyConflictCursorError(ValueError):
    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def _b64encode(payload: bytes) -> str:
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


class ObserverDiplomacyConflictCursorCodec:
    __slots__ = ("_key", "_now", "_ttl")

    def __init__(
        self,
        key: bytes,
        *,
        now: Callable[[], float] | None = None,
        ttl_seconds: int = OBSERVER_DIPLOMACY_CONFLICT_CURSOR_TTL_SECONDS,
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

    def encode(
        self,
        *,
        purpose: str,
        run_id: str,
        family: str,
        revision: str,
        boundary_tick: int,
        boundary_sequence: int | None,
        row_id: str | None,
        after_key: str | None,
    ) -> str:
        payload = {
            "purpose": purpose,
            "run_id": run_id,
            "family": family,
            "revision": revision,
            "tick": boundary_tick,
            "through_sequence": boundary_sequence,
            "row_id": row_id,
            "after_key": after_key,
            "expires_at": int(self._now()) + self._ttl,
        }
        body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return f"{_b64encode(body)}.{self._sign(body)}"

    def decode(self, token: str, *, purpose: str) -> dict[str, object]:
        try:
            encoded, signature = token.split(".", 1)
            body = _b64decode(encoded)
        except (ValueError, binascii.Error) as exc:
            raise ObserverDiplomacyConflictCursorError(
                "observer_diplomacy_cursor_invalid"
            ) from exc
        if not hmac.compare_digest(signature, self._sign(body)):
            raise ObserverDiplomacyConflictCursorError(
                "observer_diplomacy_cursor_invalid"
            )
        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise ObserverDiplomacyConflictCursorError(
                "observer_diplomacy_cursor_invalid"
            ) from exc
        if type(payload) is not dict or payload.get("purpose") != purpose:
            raise ObserverDiplomacyConflictCursorError(
                "observer_diplomacy_cursor_invalid"
            )
        if int(payload.get("expires_at", 0)) <= int(self._now()):
            raise ObserverDiplomacyConflictCursorError(
                "observer_diplomacy_cursor_expired"
            )
        return payload
