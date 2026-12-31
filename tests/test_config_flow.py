"""Tests for the config flow."""

from typing import Any
from unittest.mock import patch

from aiohttp import web
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sure_am.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import payloads
from .conftest import FakeSure

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def _submit(hass: HomeAssistant, **changes: Any) -> Any:
    """Open the form and submit it."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}
    return await _retry(hass, result, **changes)


async def _retry(hass: HomeAssistant, result: Any, **changes: Any) -> Any:
    """Submit an open form."""
    data = {CONF_API_KEY: payloads.API_KEY, CONF_VERIFY_SSL: True, **changes}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    await hass.async_block_till_done()
    return result


async def test_success(hass: HomeAssistant, sure: FakeSure) -> None:
    """An entry is created and loaded, with cleaned input."""
    result = await _submit(
        hass, url=f"{sure.url}/api/v1/", api_key=f" {payloads.API_KEY}\n"
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Example Household"
    assert result["data"] == {
        CONF_URL: sure.url,
        CONF_API_KEY: payloads.API_KEY,
        CONF_VERIFY_SSL: True,
    }
    entry = result["result"]
    assert entry.unique_id == payloads.FAMILY_ID
    assert entry.state is ConfigEntryState.LOADED


async def test_title_without_family_name(hass: HomeAssistant, sure: FakeSure) -> None:
    """A family without a name gets the default title."""
    sure.answers["family_settings"] = {**payloads.FAMILY, "name": None}
    result = await _submit(hass, url=sure.url)
    assert result["title"] == "Sure"


@pytest.mark.parametrize(
    ("answer", "errors"),
    [
        ({"status": 401}, {CONF_API_KEY: "invalid_auth"}),
        ({"status": 403}, {"base": "forbidden"}),
        ({"status": 404}, {"base": "not_sure_or_too_old"}),
        ({"status": 302, "headers": {"Location": "/"}}, {CONF_URL: "redirect"}),
        ({"status": 503}, {"base": "cannot_connect"}),
    ],
)
async def test_errors(
    hass: HomeAssistant, sure: FakeSure, answer: dict[str, Any], errors: dict[str, str]
) -> None:
    """Each error is shown, and the flow can be finished afterwards."""
    sure.override = web.Response(**answer)
    result = await _submit(hass, url=sure.url)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == errors

    sure.override = None
    result = await _retry(hass, result, url=sure.url)
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("changes", "errors"),
    [
        ({CONF_URL: "sure.local:3000"}, {CONF_URL: "invalid_url"}),
        ({CONF_API_KEY: "test\nkey"}, {CONF_API_KEY: "invalid_auth"}),
    ],
)
async def test_invalid_input(
    hass: HomeAssistant,
    sure: FakeSure,
    changes: dict[str, str],
    errors: dict[str, str],
) -> None:
    """Unusable input is reported at its field, without a request."""
    result = await _submit(hass, **{CONF_URL: sure.url, **changes})
    assert result["errors"] == errors
    assert sure.requests == []


async def test_verify_ssl(hass: HomeAssistant, sure: FakeSure) -> None:
    """The certificate option is used by the flow and by the entry."""
    with (
        patch(
            "custom_components.sure_am.config_flow.async_get_clientsession",
            wraps=async_get_clientsession,
        ) as flow,
        patch(
            "custom_components.sure_am.async_get_clientsession",
            wraps=async_get_clientsession,
        ) as setup,
    ):
        await _submit(hass, url=sure.url, verify_ssl=False)
    flow.assert_called_once_with(hass, verify_ssl=False)
    setup.assert_called_once_with(hass, verify_ssl=False)


async def test_unknown_error(
    hass: HomeAssistant, sure: FakeSure, caplog: pytest.LogCaptureFixture
) -> None:
    """An unexpected error is logged without the API key."""
    with patch(
        "custom_components.sure_am.config_flow.SureClient.version",
        side_effect=RuntimeError("boom"),
    ):
        result = await _submit(hass, url=sure.url)
    assert result["errors"] == {"base": "unknown"}
    assert "Unexpected error while connecting to Sure" in caplog.text
    assert payloads.API_KEY not in caplog.text


async def test_duplicate(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """A family is set up only once, whatever the URL is."""
    entry.add_to_hass(hass)
    result = await _submit(hass, url=f"{sure.url}/subpath")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
