"""The Sure integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    ConfigEntryNotReady,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import SureAuthError, SureClient, SureError
from .const import DOMAIN

type SureConfigEntry = ConfigEntry[SureClient]


async def async_setup_entry(hass: HomeAssistant, entry: SureConfigEntry) -> bool:
    """Set up Sure from a config entry."""
    client = SureClient(
        async_get_clientsession(hass, verify_ssl=entry.data[CONF_VERIFY_SSL]),
        entry.data[CONF_URL],
        entry.data[CONF_API_KEY],
    )

    try:
        family = await client.family()
    except SureAuthError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from err
    except SureError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"error": str(err)},
        ) from err

    # The URL may point to a different instance by now.
    if family.id != entry.unique_id:
        raise ConfigEntryError(
            translation_domain=DOMAIN, translation_key="wrong_family"
        )

    entry.runtime_data = client
    # Required before HA 2026.11
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SureConfigEntry) -> bool:
    """Unload a config entry."""
    return True
