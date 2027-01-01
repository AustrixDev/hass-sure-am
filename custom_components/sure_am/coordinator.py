"""Data update coordinator for the Sure integration."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, time
import logging
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    Account,
    BalanceSheet,
    CashFlow,
    ProviderConnection,
    SureAuthError,
    SureClient,
    SureError,
    SureRateLimitError,
)
from .const import DOMAIN, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)

type SureConfigEntry = ConfigEntry[SureCoordinator]


@dataclass(frozen=True, slots=True, kw_only=True)
class SureData:
    """Values of one update."""

    balance_sheet: BalanceSheet
    accounts: dict[str, Account]
    cash_flow: CashFlow
    connections: dict[str, ProviderConnection]
    month_start: datetime


class SureCoordinator(DataUpdateCoordinator[SureData]):
    """Fetch the data of a Sure household."""

    config_entry: SureConfigEntry
    version: str

    def __init__(
        self, hass: HomeAssistant, entry: SureConfigEntry, client: SureClient
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
            always_update=False,
        )
        self.client = client

    @override
    async def _async_setup(self) -> None:
        """Check the household and read the version."""
        with _client_errors():
            family = await self.client.family()
            self.version = (await self.client.version()).version

        # The URL may point to a different instance by now.
        if family.id != self.config_entry.unique_id:
            raise ConfigEntryError(
                translation_domain=DOMAIN, translation_key="wrong_family"
            )

    @override
    async def _async_update_data(self) -> SureData:
        """Fetch everything, one request at a time to go easy on small servers."""
        with _client_errors():
            balance_sheet = await self.client.balance_sheet()
            accounts = await self.client.accounts()
            cash_flow = await self.client.cash_flow()
            connections = await self.client.provider_connections()

        # The month starts in the time zone of the household, not in that of HA
        time_zone = await dt_util.async_get_time_zone(cash_flow.time_zone)
        return SureData(
            balance_sheet=balance_sheet,
            accounts={account.id: account for account in accounts},
            cash_flow=cash_flow,
            connections={connection.id: connection for connection in connections},
            month_start=datetime.combine(
                cash_flow.period_start,
                time.min,
                time_zone or dt_util.get_default_time_zone(),
            ),
        )


@contextmanager
def _client_errors() -> Iterator[None]:
    """Turn client errors into those that Home Assistant handles."""
    try:
        yield
    except SureAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except SureError as err:
        raise UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
            retry_after=(
                err.retry_after if isinstance(err, SureRateLimitError) else None
            ),
        ) from err
