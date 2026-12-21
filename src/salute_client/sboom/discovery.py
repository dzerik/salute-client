"""Parse StarOS DNS-SD announcements supplied by a local discovery provider."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TypeVar

from .const import DEFAULT_PORT

STAROS_SERVICE_TYPE = "_staros._tcp.local."
_Key = TypeVar("_Key", bound=str | bytes)


@dataclass(frozen=True, slots=True)
class StarOSDevice:
    """Values advertised by one physical device. A model code is not an identity."""

    host: str
    port: int
    device_id: str
    model: str | None
    name: str
    firmware: str | None


def _decode_props(raw: Mapping[_Key, object] | None) -> dict[str, str]:
    """Accept decoded TXT values and byte strings emitted by zeroconf."""
    out: dict[str, str] = {}
    if raw is None:
        return out
    for raw_key, value in raw.items():
        try:
            key = raw_key.decode("utf-8") if isinstance(raw_key, bytes) else raw_key
        except UnicodeDecodeError:
            continue
        if isinstance(value, bytes):
            try:
                out[key] = value.decode("utf-8")
            except UnicodeDecodeError:
                out[key] = value.hex()
        elif value is not None:
            out[key] = str(value)
    return out


def parse_discovery(
    host: str,
    port: int | None,
    properties: Mapping[_Key, object] | None,
    *,
    service_type: str = STAROS_SERVICE_TYPE,
    product_name: Callable[[str | None], str | None] | None = None,
) -> StarOSDevice | None:
    """Decode a StarOS announcement without opening a connection.

    Ignore unrelated services and entries without a device ID. The optional
    product catalogue only supplies fallback names for unnamed devices.
    """
    if service_type.rstrip(".").casefold() != STAROS_SERVICE_TYPE.rstrip("."):
        return None
    props = _decode_props(properties)
    device_id = props.get("id")
    if not device_id or not device_id.strip():
        return None
    model = props.get("type")
    name = props.get("name")
    if not name and product_name is not None:
        name = product_name(model)
    if not name:
        name = "TV" if (model or "").casefold() == "tv" else "SberBoom"
    return StarOSDevice(
        host=host,
        port=port or DEFAULT_PORT,
        device_id=device_id,
        name=name,
        model=model,
        firmware=props.get("v"),
    )
