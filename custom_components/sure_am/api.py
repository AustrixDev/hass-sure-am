"""Async client for the REST API of a self-hosted Sure instance.

This module must not import Home Assistant, so that it can be tested on its own
and moved to a separate package later.
"""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import partial
from http import HTTPStatus
import json
from typing import Any, Final

from aiohttp import ClientError, ClientSession, ClientTimeout
from yarl import URL

API_PATH: Final = "api/v1"
PAGE_SIZE: Final = 100  # maximum of the API
MAX_PAGES: Final = 100
DEFAULT_RETRY_AFTER: Final = 60  # seconds
REQUEST_TIMEOUT: Final = ClientTimeout(total=30)

# minor_unit_conversion from config/currencies.yml in Sure, where it is not 100.
# Not always the same as in ISO 4217, e.g. HUF.
DEFAULT_MINOR_UNITS: Final = 100
_WITHOUT_MINOR_UNITS: Final = (
    "BIF BYR CLP DJF GBX GNF HUF ISK JPY KMF KRW PYG RWF UGX VND VUV XAF "
    "XAG XAU XBA XBB XBC XBD XDR XOF XPD XPF XPT XTS"
)
MINOR_UNITS: Final[Mapping[str, int]] = {
    **dict.fromkeys(_WITHOUT_MINOR_UNITS.split(), 1),
    **dict.fromkeys(("MGA", "MRU"), 5),
    **dict.fromkeys(("BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"), 1000),
    "CLF": 10_000,
    **dict.fromkeys(("BTC", "DOGE"), 10**8),
    "ETH": 10**18,
}


class SureError(Exception):
    """Base class for all errors of the client."""


class SureInvalidUrlError(SureError):
    """The base URL cannot be used."""


class SureConnectionError(SureError):
    """Sure cannot be reached or answered with a server error."""


class SureRedirectError(SureConnectionError):
    """Sure, or a proxy in front of it, answered with a redirect."""


class SureInvalidResponseError(SureError):
    """The answer is not what the Sure API sends."""


class SureNotFoundError(SureInvalidResponseError):
    """The endpoint does not exist."""


class SureAuthError(SureError):
    """The API key is missing, wrong, expired or revoked."""


class SureForbiddenError(SureError):
    """The API key lacks a scope, or Sure rejects the host name."""


class SureRateLimitError(SureError):
    """Too many requests."""

    def __init__(self, message: str, retry_after: int) -> None:
        """Initialize the error."""
        super().__init__(message)
        self.retry_after = retry_after


@dataclass(frozen=True, slots=True, kw_only=True)
class SureVersion:
    """Version of the Sure instance."""

    version: str
    commit_sha: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Family:
    """The family (household) that the API key belongs to."""

    id: str
    name: str | None
    currency: str


@dataclass(frozen=True, slots=True, kw_only=True)
class BalanceSheet:
    """Totals in the currency of the family."""

    currency: str
    net_worth: Decimal
    assets: Decimal
    liabilities: Decimal


@dataclass(frozen=True, slots=True, kw_only=True)
class Account:
    """An account in its own currency."""

    id: str
    name: str
    balance: Decimal
    currency: str
    classification: str
    account_type: str | None
    institution_name: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class CashFlow:
    """Income and spending of the current calendar month."""

    currency: str
    time_zone: str
    period_start: date
    period_end: date
    income: Decimal
    spending: Decimal
    net_savings: Decimal
    savings_rate: Decimal | None


@dataclass(frozen=True, slots=True, kw_only=True)
class ProviderConnection:
    """A connection to a bank or another data provider."""

    id: str
    name: str
    provider: str
    requires_update: bool
    last_synced_at: datetime | None


def normalize_url(value: str) -> str:
    """Return the base URL of the instance, without the API path.

    A path in front of the API is kept, for instances behind a proxy.
    """
    try:
        url = URL(value.strip())
    except ValueError as err:
        raise SureInvalidUrlError("The URL cannot be parsed") from err

    if url.scheme not in ("http", "https") or not url.host:
        raise SureInvalidUrlError("The URL needs http:// or https:// and a host")
    if url.user is not None or url.password is not None:
        raise SureInvalidUrlError("The URL must not contain credentials")

    path = url.path.rstrip("/").removesuffix(f"/{API_PATH}").rstrip("/")
    return str(url.with_path(path)).rstrip("/")


def from_minor_units(value: int, currency: str) -> Decimal:
    """Convert a `*_cents` value of the API to an amount."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("Minor units must be an integer")
    return Decimal(value) / MINOR_UNITS.get(currency, DEFAULT_MINOR_UNITS)


class SureClient:
    """Client for the endpoints that the integration reads."""

    def __init__(self, session: ClientSession, base_url: str, api_key: str) -> None:
        """Initialize the client."""
        # aiohttp raises a ValueError for control characters in headers
        if not api_key.isprintable():
            raise SureAuthError("The API key contains control characters")
        self._session = session
        self._api_url = URL(normalize_url(base_url)) / API_PATH
        self._headers = {"Accept": "application/json", "X-Api-Key": api_key}

    async def version(self) -> SureVersion:
        """Return the version of the instance."""
        data = await self._get("version")
        with _parsing("version"):
            return SureVersion(
                version=_text(data["version"]), commit_sha=data["commit_sha"]
            )

    async def scopes(self) -> frozenset[str]:
        """Return the scopes of the API key."""
        data = await self._get("usage")
        with _parsing("usage"):
            return frozenset(_text(scope) for scope in data["api_key"]["scopes"])

    async def family(self) -> Family:
        """Return the family that the API key belongs to."""
        data = await self._get("family_settings")
        with _parsing("family_settings"):
            return Family(
                id=_text(data["id"]),
                name=data["name"],
                currency=_text(data["currency"]),
            )

    async def balance_sheet(self) -> BalanceSheet:
        """Return net worth, assets and liabilities."""
        data = await self._get("balance_sheet")
        with _parsing("balance_sheet"):
            return BalanceSheet(
                currency=_text(data["currency"]),
                net_worth=_decimal(data["net_worth"]["amount"]),
                assets=_decimal(data["assets"]["amount"]),
                liabilities=_decimal(data["liabilities"]["amount"]),
            )

    async def accounts(self) -> list[Account]:
        """Return all visible accounts, from all pages."""
        # The list can change between two pages, the dict avoids duplicates
        accounts: dict[str, Account] = {}
        for page in range(1, MAX_PAGES + 1):
            data = await self._get("accounts", {"page": page, "per_page": PAGE_SIZE})
            with _parsing("accounts"):
                for item in data["accounts"]:
                    account = _account(item)
                    accounts[account.id] = account
                if page >= int(data["pagination"]["total_pages"]):
                    return list(accounts.values())
        raise SureInvalidResponseError(f"accounts has more than {MAX_PAGES} pages")

    async def cash_flow(self) -> CashFlow:
        """Return income and spending of the current calendar month."""
        data = await self._get("cash_flow")
        with _parsing("cash_flow"):
            rate = data["savings_rate"]  # null without income
            return CashFlow(
                currency=_text(data["currency"]),
                time_zone=_text(data["time_zone"]),
                period_start=date.fromisoformat(data["period"]["start_date"]),
                period_end=date.fromisoformat(data["period"]["end_date"]),
                income=_decimal(data["income"]),
                spending=_decimal(data["spending"]),
                net_savings=_decimal(data["net_savings"]),
                savings_rate=None if rate is None else _decimal(rate),
            )

    async def provider_connections(self) -> list[ProviderConnection]:
        """Return the connections to banks and other providers."""
        data = await self._get("provider_connections")
        with _parsing("provider_connections"):
            return [_provider_connection(item) for item in data["data"]]

    async def _get(
        self, endpoint: str, params: Mapping[str, int] | None = None
    ) -> dict[str, Any]:
        """Request an endpoint and return the JSON object it answers with."""
        try:
            # No redirects, they could send the API key to another host
            async with self._session.get(
                self._api_url / endpoint,
                params=params,
                headers=self._headers,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            ) as response:
                _raise_for_status(endpoint, response.status, response.headers)
                body = await response.read()
        except TimeoutError as err:
            raise SureConnectionError(f"{endpoint}: timeout") from err
        except ClientError as err:
            raise SureConnectionError(f"{endpoint}: {type(err).__name__}") from err

        try:
            data = _loads(body)
        except ValueError as err:
            raise SureInvalidResponseError(f"{endpoint}: no JSON") from err
        if not isinstance(data, dict):
            raise SureInvalidResponseError(f"{endpoint}: no JSON object")
        return data


# Keep amounts exact
_loads = partial(json.loads, parse_float=Decimal)


def _raise_for_status(endpoint: str, status: int, headers: Mapping[str, str]) -> None:
    """Raise the matching error unless the status is 200."""
    message = f"{endpoint}: HTTP {status}"
    if status == HTTPStatus.OK:
        return
    if status == HTTPStatus.UNAUTHORIZED:
        raise SureAuthError(message)
    if status == HTTPStatus.FORBIDDEN:
        raise SureForbiddenError(message)
    if status == HTTPStatus.NOT_FOUND:
        raise SureNotFoundError(message)
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        raise SureRateLimitError(message, _retry_after(headers.get("Retry-After")))
    if HTTPStatus.MULTIPLE_CHOICES <= status < HTTPStatus.BAD_REQUEST:
        raise SureRedirectError(message)
    if status >= HTTPStatus.INTERNAL_SERVER_ERROR:
        raise SureConnectionError(message)
    raise SureInvalidResponseError(message)


def _retry_after(value: str | None) -> int:
    """Return the seconds to wait; a date or nonsense gives the default."""
    if value is not None and value.isascii() and value.isdigit() and int(value) > 0:
        return int(value)
    return DEFAULT_RETRY_AFTER


@contextmanager
def _parsing(endpoint: str) -> Iterator[None]:
    """Turn errors from an unexpected structure into a client error.

    The message names the endpoint only, because values are financial data.
    """
    try:
        yield
    except (
        ArithmeticError,
        AttributeError,
        LookupError,
        TypeError,
        ValueError,
    ) as err:
        raise SureInvalidResponseError(f"{endpoint}: unexpected structure") from err


def _text(value: Any) -> str:
    """Return a string that must not be empty."""
    if not isinstance(value, str) or not value:
        raise TypeError("Expected a string")
    return value


def _decimal(value: Any) -> Decimal:
    """Return a finite amount from a decimal string or a JSON number."""
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise TypeError("Expected a decimal")
    result = Decimal(value)
    if not result.is_finite():
        raise InvalidOperation("Expected a finite decimal")
    return result


def _account(item: Mapping[str, Any]) -> Account:
    """Parse an account."""
    currency = _text(item["currency"])
    return Account(
        id=_text(item["id"]),
        name=_text(item["name"]),
        balance=from_minor_units(item["balance_cents"], currency),
        currency=currency,
        classification=_text(item["classification"]),
        account_type=item["account_type"],
        institution_name=item["institution_name"],
    )


def _provider_connection(item: Mapping[str, Any]) -> ProviderConnection:
    """Parse a provider connection."""
    synced = item["sync"].get("last_synced_at")
    return ProviderConnection(
        id=_text(item["id"]),
        name=_text(item["name"] or item["provider"]),
        provider=_text(item["provider"]),
        requires_update=item["requires_update"] is True,  # can be null
        last_synced_at=None if synced is None else datetime.fromisoformat(synced),
    )
