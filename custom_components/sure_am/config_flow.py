"""Config flow for the Sure integration."""

import logging
from typing import Any, Final, override

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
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

USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_URL): TextSelector(
            TextSelectorConfig(type=TextSelectorType.URL)
        ),
        probatio.Required(CONF_API_KEY): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
        probatio.Required(CONF_VERIFY_SSL, default=True): bool,
    }
)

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
