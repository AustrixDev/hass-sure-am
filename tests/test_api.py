"""Tests for the API client."""

from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
from typing import Any

from aiohttp import ClientSession, ClientTimeout, web
import pytest

from custom_components.sure_am import api
from custom_components.sure_am.api import (
    SureAuthError,
    SureClient,
    SureConnectionError,
    SureError,
    SureForbiddenError,
    SureInvalidResponseError,
    SureInvalidUrlError,
    SureNotFoundError,
    SureRateLimitError,
    SureRedirectError,
    from_minor_units,
    normalize_url,
)

from . import payloads
from .conftest import FakeSure


@pytest.fixture
async def client(sure: FakeSure) -> AsyncGenerator[SureClient]:
    """Return a client for the fake server."""
    async with ClientSession() as session:
        yield SureClient(session, sure.url, payloads.API_KEY)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("http://sure.local:3000", "http://sure.local:3000"),
        (" https://sure.example.com/ ", "https://sure.example.com"),
        ("https://sure.example.com/api/v1/", "https://sure.example.com"),
        ("https://example.com/sure/api/v1", "https://example.com/sure"),
        ("https://sure.example.com/?a=b#c", "https://sure.example.com"),
    ],
)
def test_normalize_url(value: str, expected: str) -> None:
    """The base URL has no API path and no trailing slash."""
    assert normalize_url(value) == expected
    assert normalize_url(expected) == expected


@pytest.mark.parametrize(
    "value",
    [
        "sure.local:3000",
        "ftp://sure.local",
        "http://user:secret@sure.local",
        "http://sure.local:port",
    ],
)
def test_normalize_url_invalid(value: str) -> None:
    """Unusable URLs are rejected."""
    with pytest.raises(SureInvalidUrlError):
        normalize_url(value)


@pytest.mark.parametrize(
    ("value", "currency", "expected"),
    [
        (123456, "EUR", "1234.56"),
        (1234, "HUF", "1234"),
        (1234, "KWD", "1.234"),
        (6, "MGA", "1.2"),
        (12345, "CLF", "1.2345"),
        (1, "BTC", "0.00000001"),
        (1_500_000_000_000_000_001, "ETH", "1.500000000000000001"),
    ],
)
def test_from_minor_units(value: int, currency: str, expected: str) -> None:
    """The factor depends on the currency."""
    assert from_minor_units(value, currency) == Decimal(expected)


async def test_requests(sure: FakeSure, client: SureClient) -> None:
    """Requests carry the key in the header only."""
    await client.version()
    request = sure.requests[0]
    assert request.method == "GET"
    assert request.path == "/api/v1/version"
    assert request.headers["X-Api-Key"] == payloads.API_KEY
    assert "Authorization" not in request.headers
    assert payloads.API_KEY not in str(request.url)


async def test_parse(client: SureClient) -> None:
    """All endpoints are parsed."""
    assert (await client.version()).version == "2026.12.9"
    assert await client.scopes() == {"read"}

    family = await client.family()
    assert (family.id, family.name, family.currency) == (
        payloads.FAMILY_ID,
        "Example Household",
        "EUR",
    )

    sheet = await client.balance_sheet()
    assert sheet.net_worth == Decimal("7500.1")
    assert sheet.assets - sheet.liabilities == sheet.net_worth

    flow = await client.cash_flow()
    assert flow.period_start == date(2026, 12, 1)
    assert flow.income - flow.spending == flow.net_savings == Decimal("999.5")
    assert flow.savings_rate == Decimal("33.316666666666666666666666666667")

    (connection,) = await client.provider_connections()
    assert connection.requires_update
    assert connection.last_synced_at == datetime(
        2026, 12, 30, 22, 47, 41, 514000, tzinfo=UTC
    )


async def test_optional_values(sure: FakeSure, client: SureClient) -> None:
    """Values that Sure may leave empty do not fail."""
    sure.answers["family_settings"] = {**payloads.FAMILY, "name": None}
    assert (await client.family()).name is None

    sure.answers["cash_flow"] = {**payloads.CASH_FLOW, "savings_rate": None}
    assert (await client.cash_flow()).savings_rate is None

    raw = payloads.PROVIDER_CONNECTIONS["data"][0]
    sure.answers["provider_connections"] = {
        "data": [{**raw, "requires_update": None, "sync": {"syncing": False}}]
    }
    (connection,) = await client.provider_connections()
    assert not connection.requires_update
    assert connection.last_synced_at is None


async def test_json_number_keeps_precision(sure: FakeSure, client: SureClient) -> None:
    """An amount sent as a JSON number is not rounded."""
    sure.override = web.Response(
        text='{"currency": "EUR", "net_worth": {"amount": 12345678901234567.89},'
        ' "assets": {"amount": 1}, "liabilities": {"amount": 0}}',
        content_type="application/json",
    )
    assert (await client.balance_sheet()).net_worth == Decimal("12345678901234567.89")


@pytest.mark.parametrize(("count", "requests"), [(0, 1), (100, 1), (101, 2)])
async def test_accounts_pages(
    sure: FakeSure, client: SureClient, count: int, requests: int
) -> None:
    """Accounts are read from all pages."""
    sure.accounts = [payloads.account(number) for number in range(count)]
    accounts = await client.accounts()
    assert [a.id for a in accounts] == [a["id"] for a in sure.accounts]
    assert len(sure.requests) == requests


async def test_accounts_currency(sure: FakeSure, client: SureClient) -> None:
    """The amount comes from the minor units, never from the formatted text."""
    sure.accounts = [
        payloads.account(1, balance="¥1,234", balance_cents=1234, currency="JPY"),
        payloads.account(2, balance_cents=5000, classification="liability"),
    ]
    yen, loan = await client.accounts()
    assert (yen.balance, yen.currency) == (Decimal(1234), "JPY")
    assert (loan.balance, loan.classification) == (Decimal(50), "liability")


async def test_accounts_endless_pages(
    sure: FakeSure, client: SureClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A wrong page count does not cause endless requests."""
    monkeypatch.setattr(api, "MAX_PAGES", 3)
    sure.accounts = [payloads.account(number) for number in range(301)]
    with pytest.raises(SureInvalidResponseError):
        await client.accounts()
    assert len(sure.requests) == 3


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (302, SureRedirectError),
        (401, SureAuthError),
        (403, SureForbiddenError),
        (404, SureNotFoundError),
        (422, SureInvalidResponseError),
        (500, SureConnectionError),
    ],
)
async def test_status(
    sure: FakeSure, client: SureClient, status: int, error: type[SureError]
) -> None:
    """Each status raises the matching error."""
    sure.override = web.Response(
        status=status, headers={"Location": "/elsewhere"}, text="secret-body"
    )
    with pytest.raises(error) as info:
        await client.family()
    assert info.type is error
    assert "secret-body" not in str(info.value)
    assert len(sure.requests) == 1  # redirects are not followed


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("17", 17),
        ("0", 60),
        ("Wed, 30 Dec 2026 12:00:00 GMT", 60),
        (None, 60),
    ],
)
async def test_rate_limit(
    sure: FakeSure, client: SureClient, header: str | None, expected: int
) -> None:
    """The waiting time comes from Retry-After."""
    headers = {} if header is None else {"Retry-After": header}
    sure.override = web.Response(status=429, headers=headers)
    with pytest.raises(SureRateLimitError) as info:
        await client.family()
    assert info.value.retry_after == expected


async def test_timeout(
    sure: FakeSure, client: SureClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slow server is a connection error."""
    monkeypatch.setattr(api, "REQUEST_TIMEOUT", ClientTimeout(total=0.05))
    sure.delay = 0.5
    with pytest.raises(SureConnectionError, match="timeout"):
        await client.family()


async def test_refused(socket_enabled: None) -> None:
    """A closed port is a connection error."""
    async with ClientSession() as session:
        with pytest.raises(SureConnectionError):
            await SureClient(session, "http://127.0.0.1:1", "key").family()


@pytest.mark.parametrize("body", ["<html>Login</html>", "[]", "\xff"])
async def test_not_json(sure: FakeSure, client: SureClient, body: str) -> None:
    """A login page or another service is recognized."""
    sure.override = web.Response(body=body.encode("latin-1"))
    with pytest.raises(SureInvalidResponseError):
        await client.family()


@pytest.mark.parametrize(
    ("method", "endpoint", "answer"),
    [
        ("scopes", "usage", {"authentication_method": "oauth"}),
        ("family", "family_settings", {**payloads.FAMILY, "id": ""}),
        ("balance_sheet", "balance_sheet", {**payloads.BALANCE_SHEET, "assets": None}),
        (
            "balance_sheet",
            "balance_sheet",
            {**payloads.BALANCE_SHEET, "assets": payloads.money("NaN")},
        ),
        ("cash_flow", "cash_flow", {**payloads.CASH_FLOW, "income": "abc"}),
        ("cash_flow", "cash_flow", {**payloads.CASH_FLOW, "income": None}),
        ("cash_flow", "cash_flow", {**payloads.CASH_FLOW, "period": {}}),
        ("provider_connections", "provider_connections", {"data": [None]}),
    ],
)
async def test_unexpected_structure(
    sure: FakeSure,
    client: SureClient,
    method: str,
    endpoint: str,
    answer: dict[str, Any],
) -> None:
    """A changed API raises a client error, not a KeyError."""
    sure.answers[endpoint] = answer
    with pytest.raises(SureInvalidResponseError):
        await getattr(client, method)()


@pytest.mark.parametrize("cents", ["100", True])
async def test_account_without_amount(
    sure: FakeSure, client: SureClient, cents: object
) -> None:
    """A balance that is not an integer is not guessed."""
    sure.accounts = [payloads.account(1, balance_cents=cents)]
    with pytest.raises(SureInvalidResponseError):
        await client.accounts()


def test_no_home_assistant_import() -> None:
    """The client module can be used without Home Assistant."""
    script = (
        "import runpy, sys; runpy.run_path(sys.argv[1]);"
        "sys.exit(any(m.split('.')[0] == 'homeassistant' for m in sys.modules))"
    )
    path = str(Path(api.__file__))
    subprocess.run([sys.executable, "-c", script, path], check=True)
