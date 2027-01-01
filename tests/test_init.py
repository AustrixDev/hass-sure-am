"""Tests for setup and unload."""

import json
from pathlib import Path
from typing import Any

from aiohttp import web
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components import sure_am
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant

from . import payloads
from .conftest import FakeSure

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the entry."""
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_load_unload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The entry loads and unloads."""
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED  # type: ignore[comparison-overlap]


@pytest.mark.parametrize(
    ("status", "state", "key"),
    [
        (401, ConfigEntryState.SETUP_ERROR, "invalid_auth"),
        (403, ConfigEntryState.SETUP_RETRY, "cannot_connect"),
        (502, ConfigEntryState.SETUP_RETRY, "cannot_connect"),
    ],
)
async def test_setup_errors(
    hass: HomeAssistant,
    sure: FakeSure,
    entry: MockConfigEntry,
    status: int,
    state: ConfigEntryState,
    key: str,
) -> None:
    """Only a rejected key is final, everything else is tried again."""
    sure.override = web.Response(status=status)
    await _setup(hass, entry)
    assert entry.state is state
    assert entry.error_reason_translation_key == key
    # Only a new key helps against a rejected one
    assert any(entry.async_get_active_flows(hass, {SOURCE_REAUTH})) is (status == 401)


async def test_wrong_family(
    hass: HomeAssistant, sure: FakeSure, entry: MockConfigEntry
) -> None:
    """Data of another family is never mixed into the entry."""
    sure.answers["family_settings"] = {**payloads.FAMILY, "id": "other"}
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert entry.error_reason_translation_key == "wrong_family"


def test_translations_match() -> None:
    """All languages have the same keys."""

    def keys(value: Any, prefix: str = "") -> set[str]:
        if not isinstance(value, dict):
            return {prefix}
        return {k for name, v in value.items() for k in keys(v, f"{prefix}.{name}")}

    folder = Path(sure_am.__file__).parent / "translations"
    files = {p.stem: keys(json.loads(p.read_text("utf-8"))) for p in folder.iterdir()}
    assert files.keys() == {"de", "en"}
    assert files["de"] == files["en"]
