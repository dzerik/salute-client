"""Асинхронный клиент облачного API Салюта."""

from __future__ import annotations

from ..exceptions import (
    ApiError,
    AuthError,
    InvalidGrant,
    NetworkError,
    PkceError,
    ProtocolError,
    RateLimitError,
    RequestUnauthorized,
    SberError,
)
from .api import (
    DeviceAPI,
    GroupAPI,
    IndicatorAPI,
    InventoryAPI,
    PairingAPI,
    ScenarioAPI,
    ScenarioTemplatesAPI,
)
from .client import SberClient
from .dto import (
    AttributeValueDto,
    AttributeValueType,
    AttrKey,
    ColorValue,
    DesiredDeviceStateDto,
    DesiredGroupStateDto,
    DeviceDto,
    SocketMessageDto,
    Topic,
)
from .dto.devices import TypedDevice, as_typed
from .service import DeviceService, GroupService, ScenarioService, StateCache
from .transport import TopicRouter, WebSocketClient

__all__ = [
    "ApiError",
    "AttrKey",
    "AttributeValueDto",
    "AttributeValueType",
    "AuthError",
    "ColorValue",
    "DesiredDeviceStateDto",
    "DesiredGroupStateDto",
    "DeviceAPI",
    "DeviceDto",
    "DeviceService",
    "GroupAPI",
    "GroupService",
    "IndicatorAPI",
    "InvalidGrant",
    "InventoryAPI",
    "NetworkError",
    "PairingAPI",
    "PkceError",
    "ProtocolError",
    "RateLimitError",
    "RequestUnauthorized",
    "SberClient",
    "ScenarioAPI",
    "ScenarioService",
    "ScenarioTemplatesAPI",
    "SberError",
    "StateCache",
    "SocketMessageDto",
    "Topic",
    "TopicRouter",
    "TypedDevice",
    "WebSocketClient",
    "as_typed",
]
