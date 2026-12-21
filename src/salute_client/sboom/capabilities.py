"""Optional speaker hardware, read on demand without any HA or cloud state."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

from .hub import DEFAULT_CLI_PORT, HubClient, MatterDevice, ZigbeeDevice
from .iio import DEFAULT_IIO_PORT, IioCapability, IioClient, IioReading


@dataclass(slots=True)
class SpeakerCapabilities:
    """Independent functions confirmed by responses from this speaker."""

    iio: IioCapability = field(default_factory=IioCapability)
    zigbee: bool = False
    matter: bool = False

    @property
    def any(self) -> bool:
        """Whether the application should schedule further hardware reads."""
        return self.iio.any or self.zigbee or self.matter


class SpeakerHardware:
    """Read available sensors and hub inventories on one explicitly supplied host.

    No background polling is started. Call async_probe once and then
    async_refresh at the cadence chosen by the application.
    """

    def __init__(
        self,
        host: str,
        *,
        iio_port: int = DEFAULT_IIO_PORT,
        hub_port: int = DEFAULT_CLI_PORT,
    ) -> None:
        self._iio = IioClient(host, iio_port)
        self._hub = HubClient(host, hub_port)
        self.capabilities = SpeakerCapabilities()
        self.iio_reading = IioReading()
        self.zigbee_devices: list[ZigbeeDevice] = []
        self.matter_devices: list[MatterDevice] = []

    async def async_probe(self) -> SpeakerCapabilities:
        """Discover each source separately and populate the first readings."""
        iio, zigbee, matter = await asyncio.gather(
            self._iio.async_probe(),
            self._hub.async_probe(),
            self._hub.async_matter_list(),
        )
        self.capabilities = SpeakerCapabilities(iio, zigbee, matter is not None)
        if matter is not None:
            self.matter_devices = matter[0]
        self.iio_reading = await self._iio.async_read(iio)
        if zigbee:
            await self._refresh_zigbee()
        return self.capabilities

    async def _refresh_zigbee(self) -> None:
        devices = await self._hub.async_list_devices()
        if devices is not None:
            self.zigbee_devices = devices

    async def async_refresh(self, *, include_inventory: bool = True) -> None:
        """Read supported sources. A failed list request preserves the last inventory."""
        cap = self.capabilities
        if cap.iio.any:
            self.iio_reading = await self._iio.async_read(cap.iio)
        if include_inventory and cap.zigbee:
            await self._refresh_zigbee()
        if include_inventory and cap.matter:
            matter = await self._hub.async_matter_list()
            if matter is not None:
                self.matter_devices = matter[0]
