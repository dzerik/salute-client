"""IndicatorAPI — endpoints `/gateway/v1/devices/indicator/*`.

LED-индикаторы устройств (например на SberBoom): можно сменить цвет / яркость
для разных состояний (online/offline/error/notification).

Endpoints:
- `GET /devices/indicator/values` — текущие настройки + список доступных.
- `PUT /devices/indicator/values` — обновить.
"""

from __future__ import annotations

from typing import Any

from ...exceptions import ProtocolError
from ..dto import IndicatorColor, IndicatorColorBody, IndicatorColors
from ..transport import HttpTransport
from ._response import unwrap_dict, unwrap_optional_dict


class IndicatorAPI:
    """REST API for LED indicator color settings."""

    def __init__(self, transport: HttpTransport) -> None:
        self._transport = transport

    async def get(self) -> IndicatorColors:
        """Return default + current colors как `IndicatorColors` DTO."""
        resp = await self._transport.get("/devices/indicator/values")
        payload = unwrap_optional_dict(resp.json())
        result = IndicatorColors.from_dict(payload)
        if result is None:
            raise ProtocolError("IndicatorColors.from_dict returned None")
        return result

    async def get_raw(self) -> dict[str, Any]:
        """То же что `get()`, но без парсинга DTO (для отладки)."""
        resp = await self._transport.get("/devices/indicator/values")
        return unwrap_dict(resp.json())

    async def set(self, color: IndicatorColor) -> None:
        """Установить новый цвет индикатора."""
        body = IndicatorColorBody(indicator_color=color)
        await self._transport.put("/devices/indicator/values", json=body.to_dict())


# ----- helpers -----


__all__ = ["IndicatorAPI"]
