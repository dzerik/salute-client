"""Gateway endpoints that return an object, optionally wrapped in result."""

from typing import Any


def unwrap_optional_dict(payload: Any) -> dict[str, Any] | None:
    if isinstance(payload, dict) and "result" in payload and len(payload) <= 2:
        payload = payload["result"]
        if payload is None:
            return None
    if isinstance(payload, dict):
        return payload
    raise ValueError(f"Expected dict, got {type(payload).__name__}")


def unwrap_dict(payload: Any) -> dict[str, Any]:
    value = unwrap_optional_dict(payload)
    if value is None:
        raise ValueError("Expected dict, got NoneType")
    return value
