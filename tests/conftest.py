"""Fixtures for the Sure integration."""

import asyncio
from collections.abc import AsyncGenerator
from typing import Any

from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sure_am.const import DOMAIN
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL

from . import payloads


class FakeSure:
    """A Sure server on localhost, so that tests cover the real HTTP layer."""

    def __init__(self) -> None:
        """Initialize the server with valid answers."""
        self.answers: dict[str, Any] = {
            "version": payloads.VERSION,
            "usage": payloads.USAGE,
            "family_settings": payloads.FAMILY,
            "balance_sheet": payloads.BALANCE_SHEET,
            "cash_flow": payloads.CASH_FLOW,
            "provider_connections": payloads.PROVIDER_CONNECTIONS,
        }
        self.api_key = payloads.API_KEY
        self.accounts: list[dict[str, Any]] = [payloads.account(1)]
        self.override: web.Response | None = None  # replaces every answer
        self.delay: float = 0  # seconds before each answer
        self.requests: list[web.Request] = []
        self.url = ""

    async def handle(self, request: web.Request) -> web.Response:
        """Answer a request."""
        self.requests.append(request)
        await asyncio.sleep(self.delay)
        if self.override is not None:
            return self.override
        if request.headers.get("X-Api-Key") != self.api_key:
            return web.json_response({"error": "unauthorized"}, status=401)
        endpoint = request.path.rpartition("/api/v1/")[2]  # accepts a subpath
        if endpoint == "accounts":
            page, per_page = (int(request.query[k]) for k in ("page", "per_page"))
            return web.json_response(
                payloads.accounts_page(self.accounts, page, per_page)
            )
        if endpoint in self.answers:
            return web.json_response(self.answers[endpoint])
        return web.Response(status=404, text="<html></html>", content_type="text/html")


@pytest.fixture
async def sure(socket_enabled: None) -> AsyncGenerator[FakeSure]:
    """Return a running fake server."""
    fake = FakeSure()
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", fake.handle)
    server = TestServer(app)
    await server.start_server()
    fake.url = str(server.make_url("")).rstrip("/")
    yield fake
    await server.close()


@pytest.fixture
def entry(sure: FakeSure) -> MockConfigEntry:
    """Return a config entry for the fake server."""
    return MockConfigEntry(
        domain=DOMAIN,
        unique_id=payloads.FAMILY_ID,
        title="Example Household",
        data={
            CONF_URL: sure.url,
            CONF_API_KEY: payloads.API_KEY,
            CONF_VERIFY_SSL: True,
        },
    )
