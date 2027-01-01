"""Tests for the entities and the coordinator."""

from datetime import timedelta

from aiohttp import web
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from . import payloads
from .conftest import FakeSure

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")

PREFIX = "sensor.example_household"
MONTH = {"last_reset": "2026-12-01T00:00:00+01:00"}


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the entry."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def _refresh(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Fetch new data now."""
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, name: str) -> str:
    """Return the state of a sensor."""
    state = hass.states.get(f"{PREFIX}_{name}")
    assert state is not None
    return state.state


async def test_sensors(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """All values arrive with their unit, statistics settings and name."""
    sure.accounts = [
        payloads.account(1),
        payloads.account(
            2, balance_cents=5000, currency="JPY", classification="liability"
        ),
    ]
    await _setup(hass, entry)

    money = {"device_class": "monetary", "state_class": "total"}
    asset = {
        "classification": "asset",
        "account_type": "depository",
        "institution": None,
    }
    expected = {
        "net_worth": ("7500.1", "EUR", money),
        "assets": ("10000.35", "EUR", money),
        "liabilities": ("2500.25", "EUR", money),
        "income_this_month": ("3000.0", "EUR", money | MONTH),
        "spending_this_month": ("2000.5", "EUR", money | MONTH),
        "savings_this_month": ("999.5", "EUR", money | MONTH),
        "savings_rate": (
            "33.316666666666666666666666666667",
            "%",
            {"state_class": "measurement"},
        ),
        "account_1": ("1234.56", "EUR", money | asset),
        "account_2": ("5000", "JPY", money | asset | {"classification": "liability"}),
        "example_bank_last_sync": (
            "2026-12-30T22:47:41+00:00",
            None,
            {"device_class": "timestamp"},
        ),
        "example_bank_connection": ("on", None, {"device_class": "problem"}),
    }
    states = {}
    for state in hass.states.async_all():
        attributes = dict(state.attributes)
        name = attributes.pop("friendly_name")
        assert name.startswith("Example Household ")
        unit = attributes.pop("unit_of_measurement", None)
        states[state.entity_id.partition(".example_household_")[2]] = (
            state.state,
            unit,
            attributes,
        )
    assert states == expected


async def test_registry(
    hass: HomeAssistant,
    sure: FakeSure,
    entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """IDs stay the same forever, as the history depends on them."""
    await _setup(hass, entry)
    entities = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    account_id = payloads.account(1)["id"]
    connection_id = payloads.PROVIDER_CONNECTIONS["data"][0]["id"]
    assert {e.unique_id.removeprefix(f"{payloads.FAMILY_ID}_") for e in entities} == {
        "net_worth",
        "assets",
        "liabilities",
        "monthly_income",
        "monthly_spending",
        "monthly_savings",
        "savings_rate",
        f"account_{account_id}",
        f"connection_{connection_id}",
        f"last_sync_{connection_id}",
    }
    diagnostic = {
        e.unique_id.rpartition("_")[0].removeprefix(f"{payloads.FAMILY_ID}_")
        for e in entities
        if e.entity_category is EntityCategory.DIAGNOSTIC
    }
    assert diagnostic == {"connection", "last_sync"}
    (device,) = dr.async_entries_for_config_entry(device_registry, entry.entry_id)
    assert (device.sw_version, device.configuration_url) == ("2026.12.9", sure.url)


@pytest.mark.parametrize(("currency", "digits"), [("EUR", 2), ("HUF", 0), ("KWD", 3)])
async def test_display_precision(
    hass: HomeAssistant,
    sure: FakeSure,
    entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    currency: str,
    digits: int,
) -> None:
    """Amounts are shown with the decimal places of their currency."""
    sure.accounts = [payloads.account(1, currency=currency)]
    sure.answers["balance_sheet"] = {**payloads.BALANCE_SHEET, "currency": currency}
    await _setup(hass, entry)
    for name in ("net_worth", "account_1"):
        entity = entity_registry.async_get(f"{PREFIX}_{name}")
        assert entity is not None
        assert entity.options["sensor"]["suggested_display_precision"] == digits


async def test_savings_rate_without_income(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """Without income there is no rate, which is not the same as 0 %."""
    sure.answers["cash_flow"] = {**payloads.CASH_FLOW, "savings_rate": None}
    await _setup(hass, entry)
    assert _state(hass, "savings_rate") == "unknown"


async def test_accounts_change(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """New accounts appear, missing ones become unavailable and can come back."""
    await _setup(hass, entry)

    sure.accounts = [payloads.account(2)]
    await _refresh(hass, entry)
    assert _state(hass, "account_1") == "unavailable"
    assert _state(hass, "account_2") == "1234.56"

    sure.accounts = [payloads.account(1, balance_cents=100), payloads.account(2)]
    await _refresh(hass, entry)
    assert _state(hass, "account_1") == "1"


async def test_connections_change(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """Connections come and go like accounts, and may lack a name or a sync."""
    await _setup(hass, entry)
    (first,) = payloads.PROVIDER_CONNECTIONS["data"]
    second = {
        **first,
        "id": "second",
        "name": None,
        "requires_update": None,
        "sync": {**first["sync"], "last_synced_at": None},
    }

    def states() -> list[str | None]:
        entities = (
            f"binary_{PREFIX}_example_bank_connection",
            f"{PREFIX}_example_bank_last_sync",
            f"binary_{PREFIX}_enable_banking_connection",
            f"{PREFIX}_enable_banking_last_sync",
        )
        found = (hass.states.get(entity) for entity in entities)
        return [state.state if state else None for state in found]

    sure.answers["provider_connections"] = {"data": [second]}
    await _refresh(hass, entry)
    assert states() == ["unavailable", "unavailable", "off", "unknown"]

    sure.answers["provider_connections"] = {
        "data": [{**first, "requires_update": False}, second]
    }
    await _refresh(hass, entry)
    assert states() == ["off", "2026-12-30T22:47:41+00:00", "off", "unknown"]


@pytest.mark.parametrize(
    ("time_zone", "last_reset"),
    [
        ("America/New_York", "2027-01-01T00:00:00-05:00"),
        ("Mars/Olympus", "2027-01-01T00:00:00-08:00"),  # falls back to HA
    ],
)
async def test_new_month(
    hass: HomeAssistant,
    sure: FakeSure,
    entry: MockConfigEntry,
    time_zone: str,
    last_reset: str,
) -> None:
    """The reset follows the period of Sure, in the time zone of the household."""
    await _setup(hass, entry)
    sure.answers["cash_flow"] = {
        **payloads.CASH_FLOW,
        "time_zone": time_zone,
        "period": {"start_date": "2027-01-01", "end_date": "2027-01-01"},
        "income": "0.0",
    }
    await _refresh(hass, entry)
    state = hass.states.get(f"{PREFIX}_income_this_month")
    assert state is not None
    assert (state.state, state.attributes["last_reset"]) == ("0.0", last_reset)


@pytest.mark.parametrize("status", [401, 502])
async def test_outage(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry, status: int
) -> None:
    """Nothing is shown during an outage, and it ends without a restart."""
    await _setup(hass, entry)
    sure.override = web.Response(status=status)
    await _refresh(hass, entry)
    assert {state.state for state in hass.states.async_all()} == {"unavailable"}

    sure.override = None
    await _refresh(hass, entry)
    assert _state(hass, "net_worth") == "7500.1"
    assert _state(hass, "account_1") == "1234.56"


@pytest.mark.parametrize(("status", "minutes"), [(502, 15), (429, 5)])
async def test_next_update(
    hass: HomeAssistant,
    sure: FakeSure,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    status: int,
    minutes: int,
) -> None:
    """The next attempt is after 15 minutes, or when the rate limit ends."""

    async def requests_after(wait: timedelta) -> int:
        sure.requests.clear()
        freezer.tick(wait)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
        return len(sure.requests)

    await _setup(hass, entry)
    sure.override = web.Response(status=status, headers={"Retry-After": "300"})
    await _refresh(hass, entry)
    sure.override = None

    assert await requests_after(timedelta(minutes=minutes - 1)) == 0
    assert await requests_after(timedelta(minutes=1, seconds=5)) == 4
