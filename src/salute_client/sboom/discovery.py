"""Parse StarOS DNS-SD announcements supplied by a local discovery provider."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import TypeVar

from .._network import validate_host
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

    def matches(self, serial: str, product: str) -> bool:
        """Match a stored raw or product-qualified ID, never a suffix or a display name."""
        return (
            bool(serial and product)
            and product.casefold() != "stereopair"
            and self.model in (None, product)
            and self.device_id in (serial, f"{product}_{serial}")
        )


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


class StarOSIdentityError(ValueError):
    """The discovered device is not the requested physical speaker."""


class StarOSResolver:
    """Select a Cast address without owning a network stack or sending commands.

    Use one instance per account. The caller must authenticate every connection,
    including an existing local control channel, and remember only verified peers.
    """

    def __init__(self) -> None:
        self._verified: dict[tuple[str, str], str] = {}

    def remember(self, serial: str, product: str, host: str) -> None:
        """Record a peer after certificate verification, never from an announcement."""
        self._verified[serial, product] = validate_host(host)

    async def resolve(
        self,
        serial: str,
        product: str,
        *,
        active: StarOSDevice | None,
        configured: StarOSDevice | None,
        probe: Callable[[str], Awaitable[bool]],
        discover: Callable[[], Awaitable[StarOSDevice | None]],
    ) -> str | None:
        """Prefer a live channel, then verified and configured IPs, then fresh DNS-SD.

        The probe must check server identity without transmitting credentials or
        media. Returning False discards an outdated address before discovery.
        """
        if not serial or not product or product.casefold() == "stereopair":
            raise StarOSIdentityError("Expected a physical speaker")
        live = _cast_host(active, serial, product)
        if live is not None:
            return live
        key = (serial, product)
        previous = self._verified.get(key)
        saved = _cast_host(configured, serial, product)
        for host in dict.fromkeys((previous, saved)):
            if host is None:
                continue
            if await probe(host):
                self.remember(serial, product, host)
                return host
            if self._verified.get(key) == host:
                del self._verified[key]

        device = await discover()
        if device is None:
            return None
        # A fresh TXT record must include both raw fields, even if a legacy
        # configuration was saved without a model or with a qualified ID.
        if device.device_id != serial or device.model != product:
            raise StarOSIdentityError("Unexpected StarOS identity")
        return _cast_host(device, serial, product)


def _cast_host(device: StarOSDevice | None, serial: str, product: str) -> str | None:
    if device is None or device.port != DEFAULT_PORT or not device.matches(serial, product):
        return None
    try:
        return validate_host(device.host)
    except ValueError:
        return None
