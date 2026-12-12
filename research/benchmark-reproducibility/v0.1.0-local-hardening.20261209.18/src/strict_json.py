"""Strict JSON decoding for package metadata and privacy-sensitive content."""
from __future__ import annotations

import json
from typing import Any


class DuplicateJSONKeyError(json.JSONDecodeError):
    """Raised when an object repeats a key and could hide ambiguous payloads."""

    def __init__(self, key: str) -> None:
        super().__init__(f"duplicate JSON object key {key!r}", "", 0)


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build one JSON object while rejecting duplicate keys at every nesting level."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateJSONKeyError(key)
        result[key] = value
    return result


def _reject_non_json_constant(value: str) -> Any:
    """Reject JavaScript-style numeric constants that RFC 8259 does not allow."""
    raise json.JSONDecodeError(f"non-standard JSON constant {value!r}", value, 0)


def strict_json_loads(document: str) -> Any:
    """Decode JSON without accepting duplicate keys or non-standard constants."""
    return json.loads(
        document,
        object_pairs_hook=_unique_json_object,
        parse_constant=_reject_non_json_constant,
    )
