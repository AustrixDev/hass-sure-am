"""Diagnostics for the Sure integration."""

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant

from .api import SureError
from .coordinator import SureConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SureConfigEntry
) -> dict[str, Any]:
    """Return what helps with an issue, but no names, URL, key or amounts."""
    result: dict[str, Any] = {
        "state": entry.state.value,
        "error": entry.error_reason_translation_key,
        "error_details": entry.error_reason_translation_placeholders,
        "verify_ssl": entry.data[CONF_VERIFY_SSL],
    }
    if entry.state is not ConfigEntryState.LOADED:
        return result

    coordinator = entry.runtime_data
    data = coordinator.data
    error = coordinator.last_exception
    cause = error.__cause__ if error else None
    return {
        **result,
        "sure_version": coordinator.version,
        "last_update_success": coordinator.last_update_success,
        # Only our own messages are known to contain no values
        "last_error": (
            str(cause)
            if isinstance(cause, SureError)
            else error and type(error).__name__
        ),
        "currency": data.balance_sheet.currency,
        "month": {
            "currency": data.cash_flow.currency,
            "time_zone": data.cash_flow.time_zone,
            "start": data.cash_flow.period_start.isoformat(),
        },
        "accounts": [
            {
                "account_type": account.account_type,
                "classification": account.classification,
                "currency": account.currency,
            }
            for account in data.accounts.values()
        ],
        "connections": [
            {
                "provider": connection.provider,
                "requires_update": connection.requires_update,
                "last_synced_at": (
                    connection.last_synced_at.isoformat()
                    if connection.last_synced_at
                    else None
                ),
            }
            for connection in data.connections.values()
        ],
    }
