"""Reject compressed network streams without changing a caller's HTTP client."""

import httpx
import pytest

from salute_client.audio import AudioSourceError, AudioStream
from salute_client.exceptions import NetworkError
from salute_client.home.auth import (
    AuthManager,
    CompanionTokens,
    InMemoryTokenStore,
    exchange_for_companion_token,
)
from salute_client.home.transport import HttpTransport


class Body(httpx.AsyncByteStream):
    read = False
    closed = False

    async def __aiter__(self):
        self.read = True
        yield b"{}"

    async def aclose(self):
        self.closed = True


@pytest.mark.parametrize("route", ["gateway", "login", "audio"])
@pytest.mark.parametrize("encoding", ["gzip", "identity, identity", "unknown"])
async def test_reject_encoded_response_before_reading(route, encoding):
    body = Body()
    requests = []

    def serve(request):
        requests.append(request)
        return httpx.Response(200, headers={"Content-Encoding": encoding}, stream=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as http:
        original = http.headers.copy()
        if route == "gateway":
            store = InMemoryTokenStore(initial=CompanionTokens(access_token="TOK", expires_in=3600))
            auth = AuthManager(http=http, store=store)
            async with HttpTransport(http=http, auth=auth, owns_http=False) as transport:
                with pytest.raises(NetworkError):
                    await transport.get("/devices/")
        elif route == "login":
            with pytest.raises(NetworkError):
                await exchange_for_companion_token(http, "test")
        else:
            stream = AudioStream("https://example.test/stream", http=http)
            try:
                with pytest.raises(AudioSourceError):
                    await anext(stream)
            finally:
                await stream.async_aclose()

        assert http.headers == original and not http.is_closed
        assert body.closed and not body.read
        assert len(requests) == 1
        assert requests[0].headers["accept-encoding"] == "identity"
