"""Config flow for the Sure integration."""

from collections.abc import Mapping
import logging
from typing import Any, Final, override

import probatio

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    Family,
    SureAuthError,
    SureClient,
    SureError,
    SureForbiddenError,
    SureInvalidResponseError,
    SureInvalidUrlError,
    SureRedirectError,
    normalize_url,
)
from .const import DEFAULT_TITLE, DOMAIN

_LOGGER = logging.getLogger(__name__)

URL_FIELD: Final = {
    probatio.Required(CONF_URL): TextSelector(
        TextSelectorConfig(type=TextSelectorType.URL)
    )
}
API_KEY_FIELD: Final = {
    probatio.Required(CONF_API_KEY): TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD)
    )
}
VERIFY_SSL_FIELD: Final = {probatio.Required(CONF_VERIFY_SSL, default=True): bool}

USER_SCHEMA = probatio.Schema({**URL_FIELD, **API_KEY_FIELD, **VERIFY_SSL_FIELD})
REAUTH_SCHEMA = probatio.Schema(API_KEY_FIELD)
RECONFIGURE_SCHEMA = probatio.Schema({**URL_FIELD, **VERIFY_SSL_FIELD})

# Error, form field, translation key. First match wins, so subclasses go first.
ERRORS: Final[tuple[tuple[type[SureError], str, str], ...]] = (
    (SureInvalidUrlError, CONF_URL, "invalid_url"),
    (SureRedirectError, CONF_URL, "redirect"),
    (SureAuthError, CONF_API_KEY, "invalid_auth"),
    (SureForbiddenError, "base", "forbidden"),
    (SureInvalidResponseError, "base", "not_sure_or_too_old"),
    (SureError, "base", "cannot_connect"),
)


class SureConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the setup of a Sure instance."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the URL and the API key."""
        errors: dict[str, str] = {}

        if user_input is not None:
            data, family, errors = await self._async_validate(user_input)
            if family is not None:
                await self.async_set_unique_id(family.id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=family.name or DEFAULT_TITLE, data=data
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start when Sure rejects the API key."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new API key."""
        return await self._async_update_entry(
            self._get_reauth_entry(), "reauth_confirm", REAUTH_SCHEMA, user_input
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new URL and the certificate option."""
        entry = self._get_reconfigure_entry()
        return await self._async_update_entry(
            entry,
            "reconfigure",
            self.add_suggested_values_to_schema(
                RECONFIGURE_SCHEMA, user_input or entry.data
            ),
            user_input,
        )

    async def _async_update_entry(
        self,
        entry: ConfigEntry,
        step_id: str,
        schema: probatio.Schema,
        user_input: dict[str, Any] | None,
    ) -> ConfigFlowResult:
        """Show the form until its input works, then update the entry."""
        errors: dict[str, str] = {}

        if user_input is not None:
            data, family, errors = await self._async_validate(
                {**entry.data, **user_input}
            )
            if family is not None:
                await self.async_set_unique_id(family.id)
                self._abort_if_unique_id_mismatch(reason="wrong_family")
                return self.async_update_reload_and_abort(entry, data=data)
            # An error of a field that this form does not have would stay hidden
            errors = {
                field if field in user_input else "base": key
                for field, key in errors.items()
            }

        return self.async_show_form(
            step_id=step_id,
            data_schema=schema,
            errors=errors,
            description_placeholders={"name": entry.title},
        )

    async def _async_validate(
        self, user_input: dict[str, Any]
    ) -> tuple[dict[str, Any], Family | None, dict[str, str]]:
        """Return the data to store, and either the family or the errors."""
        data = {**user_input, CONF_API_KEY: user_input[CONF_API_KEY].strip()}
        try:
            data[CONF_URL] = normalize_url(user_input[CONF_URL])
            client = SureClient(
                async_get_clientsession(self.hass, verify_ssl=data[CONF_VERIFY_SSL]),
                data[CONF_URL],
                data[CONF_API_KEY],
            )
            # Only exists since Sure 0.7.7, so older versions fail here
            await client.version()
            family = await client.family()
        except SureError as err:
            return (
                data,
                None,
                next(
                    {field: key} for kind, field, key in ERRORS if isinstance(err, kind)
                ),
            )
        except Exception:
            _LOGGER.exception("Unexpected error while connecting to Sure")
            return data, None, {"base": "unknown"}
        return data, family, {}
