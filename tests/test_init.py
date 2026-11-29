"""Tests for setting up and unloading the integration."""

from __future__ import annotations

import aiohttp
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.cyberq.const import DOMAIN
from custom_components.cyberq.strategy import STRATEGY_FILE, STRATEGY_URL

from .conftest import HOST, WIFI_MAC, WIFI_SERIAL, FakeCyberqWifi


async def test_setup_and_unload(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """The entry loads and unloads."""
    assert init_integration.state is ConfigEntryState.LOADED

    assert await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()
    assert init_integration.state is ConfigEntryState.NOT_LOADED


async def test_device_info(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """The device is registered with what the CyberQ reports."""
    device = device_registry.async_get_device(identifiers={(DOMAIN, WIFI_SERIAL)})
    assert device is not None
    assert device.name == f"CyberQ {WIFI_SERIAL}"
    assert device.manufacturer == "BBQ Guru"
    assert device.model == "CyberQ WiFi"
    assert device.serial_number == WIFI_SERIAL
    assert device.sw_version == "1.7"
    assert device.connections == {(dr.CONNECTION_NETWORK_MAC, WIFI_MAC.lower())}
    assert device.configuration_url == f"http://{HOST}/"


async def test_setup_retry_when_unreachable(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberqWifi,
) -> None:
    """A device that can't be reached on startup is retried."""
    mock_cyberq_wifi.error = aiohttp.ClientError()
    mock_config_entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(mock_config_entry.entry_id)
    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_strategy_is_served(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_client: ClientSessionGenerator,
) -> None:
    """The dashboard strategy is served and loaded on every frontend."""
    client = await hass_client()
    response = await client.get(STRATEGY_URL)
    assert response.status == 200
    assert await response.read() == STRATEGY_FILE.read_bytes()

    frontend_urls = hass.data["frontend_extra_module_url"].urls
    assert f"{STRATEGY_URL}?v=0.0.0" in frontend_urls
