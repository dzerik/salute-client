"""Only protocol status and known error codes can cross the auth boundary."""

import httpx
import pytest

from salute_client.exceptions import ApiError, AuthError
from salute_client.home.auth.companion import exchange_for_companion_token
from salute_client.home.auth.oauth import _parse_token_response
from salute_client.home.auth.tokens import CompanionTokens, SberIdTokens

MARKER = "sensitive-sample"


@pytest.mark.parametrize("status", [200, 400, 401, 403, 502])
@pytest.mark.parametrize("oauth", [True, False])
async def test_auth_does_not_echo_provider_payloads(status, oauth):
    response = httpx.Response(
        status, json={"refresh_token": MARKER, "error": MARKER, "error_description": MARKER}
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: response)) as http:
        with pytest.raises((ApiError, AuthError)) as caught:
            if oauth:
                _parse_token_response(response, grant="refresh_token")
            else:
                await exchange_for_companion_token(http, "sample")
    assert MARKER not in repr(caught.value)
    assert MARKER not in repr(vars(caught.value))


def test_tokens_do_not_log_secrets():
    for model in (CompanionTokens, SberIdTokens):
        value = model(access_token=MARKER, refresh_token=MARKER)
        assert MARKER not in repr(value)
        assert value.to_dict()["refresh_token"] == MARKER
