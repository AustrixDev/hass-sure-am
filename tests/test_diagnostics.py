"""Tests for the diagnostics."""

from aiohttp import web
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sure_am.diagnostics import async_get_config_entry_diagnostics
from homeassistant.core import HomeAssistant

from .conftest import FakeSure

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def test_loaded(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """The file has no names, IDs, URL, key or amounts, so compare all of it."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    expected = {
        "state": "loaded",
        "error": None,
        "error_details": None,
        "verify_ssl": True,
        "sure_version": "2026.12.9",
        "last_update_success": True,
        "last_error": None,
        "currency": "EUR",
        "month": {
            "currency": "EUR",
            "time_zone": "Europe/Berlin",
            "start": "2026-12-01",
        },
        "accounts": [
            {
                "account_type": "depository",
                "classification": "asset",
                "currency": "EUR",
            }
        ],
        "connections": [
            {
                "provider": "enable_banking",
                "requires_update": True,
                "last_synced_at": "2026-12-30T17:47:41.514000-05:00",
            }
        ],
    }
    assert await async_get_config_entry_diagnostics(hass, entry) == expected

    sure.override = web.Response(status=502)
    await entry.runtime_data.async_refresh()
    assert await async_get_config_entry_diagnostics(hass, entry) == {
        **expected,
        "last_update_success": False,
        "last_error": "balance_sheet: HTTP 502",
    }


async def test_setup_failed(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """The file is available and says why the setup failed."""
    entry.add_to_hass(hass)
    sure.override = web.Response(status=403)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert await async_get_config_entry_diagnostics(hass, entry) == {
        "state": "setup_retry",
        "error": "cannot_connect",
        "error_details": {"error": "family_settings: HTTP 403"},
        "verify_ssl": True,
    }
