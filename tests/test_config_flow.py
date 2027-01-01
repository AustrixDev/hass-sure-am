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


async def test_reauth(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """A key that is revoked during operation can be replaced."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    sure.api_key = "new-key"
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "reauth_confirm"

    async def submit(key: str) -> Any:
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {CONF_API_KEY: key}
        )
        await hass.async_block_till_done()
        return result

    result = await submit("wrong-key")
    assert result["errors"] == {CONF_API_KEY: "invalid_auth"}

    # The form has no URL field, so the error has to be shown above it
    sure.override = web.Response(status=302, headers={"Location": "/"})
    result = await submit("new-key")
    assert result["errors"] == {"base": "redirect"}

    sure.override = None
    result = await submit("new-key\n")
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
    assert entry.data == {
        CONF_URL: sure.url,
        CONF_API_KEY: "new-key",
        CONF_VERIFY_SSL: True,
    }
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.last_update_success


async def test_reconfigure(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """The URL and the certificate option can be changed, the key stays."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_URL: "http://127.0.0.1:1"}
    )
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    suggested = {
        str(field): field.description["suggested_value"]
        for field in result["data_schema"].schema
    }
    assert suggested == {CONF_URL: "http://127.0.0.1:1", CONF_VERIFY_SSL: True}

    data = {CONF_URL: f"{sure.url}/", CONF_VERIFY_SSL: False}
    sure.override = web.Response(status=401)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["errors"] == {"base": "invalid_auth"}

    sure.override = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
    assert entry.data == {
        CONF_URL: sure.url,
        CONF_API_KEY: payloads.API_KEY,
        CONF_VERIFY_SSL: False,
    }
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize("step", ["reauth", "reconfigure"])
async def test_change_to_wrong_family(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry, step: str
) -> None:
    """An entry never moves to another household."""
    entry.add_to_hass(hass)
    before = dict(entry.data)
    sure.answers["family_settings"] = {**payloads.FAMILY, "id": "other"}
    sure.api_key = "other-key" if step == "reauth" else payloads.API_KEY
    data: dict[str, Any]
    if step == "reauth":
        result = await entry.start_reauth_flow(hass)
        data = {CONF_API_KEY: "other-key"}
    else:
        result = await entry.start_reconfigure_flow(hass)
        data = {CONF_URL: f"{sure.url}/other", CONF_VERIFY_SSL: True}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_family"
    assert entry.data == before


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
