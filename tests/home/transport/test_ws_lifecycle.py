"""Повторное открытие остановленного WebSocket-клиента."""

from unittest.mock import AsyncMock

import pytest

from salute_client.home import WebSocketClient


async def test_context_exit_permanently_stops_websocket_before_first_connection():
    factory = AsyncMock()
    client = WebSocketClient(AsyncMock(), AsyncMock(), factory=factory)

    async with client:
        assert not client.is_connected

    with pytest.raises(RuntimeError, match="stopped"):
        async with client:
            pytest.fail("A stopped client must not be reopened")
    factory.assert_not_awaited()
