"""Одновременный запуск каналов и завершение авторизации во время обновления."""

import asyncio
from unittest.mock import AsyncMock

import httpx
import pytest

from salute_client.exceptions import AuthError, InvalidGrant
from salute_client.home.auth import (
    AuthManager,
    CompanionTokens,
    CsafrontAuthManager,
    CsafrontTokens,
    InMemoryTokenStore,
    SberIdTokens,
)
from salute_client.home.auth.companion import exchange_for_companion_token
from salute_client.home.auth.csafront import verify_otp


@pytest.mark.parametrize("manager_type", [AuthManager, CsafrontAuthManager])
async def test_concurrent_first_requests_share_one_store_read(manager_type):
    async def load():
        await asyncio.sleep(0)  # Второй запрос приходит до завершения чтения.
        if manager_type is AuthManager:
            return CompanionTokens(access_token="cached")
        return CsafrontTokens("access", "refresh", "cached", "client")

    store = AsyncMock()
    store.load.side_effect = load
    http = AsyncMock(spec=httpx.AsyncClient)
    manager = manager_type(http, store)
    result = await asyncio.gather(manager.access_token(), manager.access_token())

    assert result == ["cached", "cached"]
    store.load.assert_awaited_once_with()
    assert not http.mock_calls


async def test_bearer_without_refresh_recovers_after_login_and_skips_stale_401():
    http = AsyncMock(spec=httpx.AsyncClient)
    manager = AuthManager(http, InMemoryTokenStore())
    bearer = manager.sberid_bearer()
    with pytest.raises(InvalidGrant, match="No SberID tokens"):
        await bearer.access_token()

    manager.set_sberid_tokens(SberIdTokens("old"))
    with pytest.raises(InvalidGrant, match="no refresh_token"):
        await bearer.force_refresh("old")

    manager.set_sberid_tokens(SberIdTokens("new", refresh_token="refresh"))
    await bearer.force_refresh("old")
    assert await bearer.access_token() == "new"
    assert not http.mock_calls


async def test_logout_during_refresh_callback_never_returns_the_new_bearer():
    async def logout(tokens):
        assert tokens.access_token == "rotated"
        await manager.clear()

    def refresh(request):
        return httpx.Response(200, json={"access_token": "rotated", "refresh_token": "second"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(refresh)) as http:
        manager = AuthManager(
            http,
            InMemoryTokenStore(),
            sberid_tokens=SberIdTokens("expired", refresh_token="first", obtained_at=0),
            on_sberid_refreshed=logout,
        )
        with pytest.raises(InvalidGrant, match="No SberID tokens"):
            await manager.sberid_bearer().access_token()

    assert not manager.has_sberid_refresh


async def test_empty_redirect_code_does_not_hide_top_level_otp_result():
    response = {
        "response_data": {"redirect_uri": "homuzapp://host?code=&state=state"},
        "authcode": "valid",
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=response))
    async with httpx.AsyncClient(transport=transport) as http:
        assert await verify_otp(http, "operation", "0000") == "valid"


async def test_companion_rejects_non_object_even_if_it_contains_a_token():
    payload = [{"token": "irrelevant"}]
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(AuthError, match="missing access_token"):
            await exchange_for_companion_token(http, "test")
