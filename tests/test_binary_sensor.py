"""Tests for the binary sensor platform."""

from __future__ import annotations

import pytest
from homeassistant.const import STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from .conftest import FakeCyberqWifi, async_setup_integration, entity_id


async def test_not_reported_by_wifi(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberqWifi,
    entity_registry: er.EntityRegistry,
) -> None:
    """The WiFi doesn't report a shorted fan, so there's no entity."""
    await async_setup_integration(hass, mock_config_entry, [Platform.BINARY_SENSOR])

    assert not er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_fan_shorted(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberqWifi,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """A device that reports FAN_SHORTED gets a binary sensor."""
    status = mock_cyberq_wifi.pages["status.xml"]
    mock_cyberq_wifi.pages["status.xml"] = status.replace(
        "</nutcstatus>", "   <FAN_SHORTED>1</FAN_SHORTED>\r\n</nutcstatus>"
    )

    await async_setup_integration(hass, mock_config_entry, [Platform.BINARY_SENSOR])

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)
    assert hass.states.get(entity_id(hass, "binary_sensor", "fan_shorted")).state == (
        STATE_ON
    )
