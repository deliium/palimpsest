"""Small strict-JSON helpers shared by the V4-65 design layer."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

__all__ = [
    "CausalDesignError",
    "require_exact_keys",
    "require_seed",
    "require_text",
]

_MAX_SEED: Final[int] = (2**32) - 1
_MAX_TEXT: Final[int] = 128


class CausalDesignError(ValueError):
    """Closed validation failure for a V4-65 study design."""

    def __init__(self, code: str, path: str = "$") -> None:
        self.code = code
        self.path = path
        super().__init__(code)


def require_exact_keys(
    value: Mapping[str, object], expected: frozenset[str], path: str
) -> None:
    if frozenset(value.keys()) != expected:
        raise CausalDesignError("unknown_or_missing_keys", path)


def require_text(value: object, path: str, *, maximum: int = _MAX_TEXT) -> str:
    if type(value) is not str:
        raise CausalDesignError("invalid_text", path)
    if not value or len(value) > maximum:
        raise CausalDesignError("invalid_text_length", path)
    if value != value.strip():
        raise CausalDesignError("invalid_text_whitespace", path)
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise CausalDesignError("invalid_text_control", path)
    return value


def require_seed(value: object, path: str) -> int:
    if isinstance(value, bool) or type(value) is not int:
        raise CausalDesignError("invalid_seed", path)
    if value < 0 or value > _MAX_SEED:
        raise CausalDesignError("invalid_seed_range", path)
    return value
