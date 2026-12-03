"""Purpose-bound HMAC cursors for ``observer-economy-v1`` pages."""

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
    "OBSERVER_ECONOMY_CURSOR_TTL_SECONDS",
    "ObserverEconomyCursorCodec",
    "ObserverEconomyCursorError",
]

OBSERVER_ECONOMY_CURSOR_TTL_SECONDS: Final[int] = 900
_MIN_KEY_BYTES: Final[int] = 32


class ObserverEconomyCursorError(ValueError):
    def __init__(self, reason_code: str) -> None:
        self.reason_code = reason_code
        super().__init__(reason_code)


def _b64encode(payload: bytes) -> str:
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


class ObserverEconomyCursorCodec:
    __slots__ = ("_key", "_now", "_ttl")

    def __init__(
        self,
        key: bytes,
        *,
        now: Callable[[], float] | None = None,
        ttl_seconds: int = OBSERVER_ECONOMY_CURSOR_TTL_SECONDS,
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
        run_id: str,
        family: str,
        tick: int,
        publication_cutoff: int,
        window_index: int,
        selector: str | None,
        limit: int,
        revision: str,
        after_key: str | None,
    ) -> str:
        body = json.dumps(
            {
                "purpose": "observer-economy",
                "run_id": run_id,
                "family": family,
                "tick": tick,
                "cutoff": publication_cutoff,
                "window_index": window_index,
                "selector": selector,
                "limit": limit,
                "revision": revision,
                "after_key": after_key,
                "expires_at": int(self._now()) + self._ttl,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
        return f"{_b64encode(body)}.{self._sign(body)}"

    def decode(self, token: str) -> dict[str, object]:
        try:
            encoded, signature = token.split(".", 1)
            body = _b64decode(encoded)
        except (ValueError, binascii.Error) as exc:
            raise ObserverEconomyCursorError("observer_economy_cursor_invalid") from exc
        if not hmac.compare_digest(signature, self._sign(body)):
            raise ObserverEconomyCursorError("observer_economy_cursor_invalid")
        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise ObserverEconomyCursorError("observer_economy_cursor_invalid") from exc
        if type(payload) is not dict or payload.get("purpose") != "observer-economy":
            raise ObserverEconomyCursorError("observer_economy_cursor_invalid")
        if int(payload.get("expires_at", 0)) <= int(self._now()):
            raise ObserverEconomyCursorError("observer_economy_cursor_expired")
        return payload
