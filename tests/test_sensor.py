"""Tests for the sensor platform."""

from __future__ import annotations

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from .conftest import (
    DEVICE_NAME,
    FakeCyberq,
    async_poll,
    async_setup_integration,
    entity_id,
)

pytestmark = pytest.mark.usefixtures("entity_registry_enabled_by_default")


@pytest.fixture
def platforms() -> list[Platform]:
    """Set up only the sensor platform."""
    return [Platform.SENSOR]


async def test_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """The sensors match the WiFi capture."""
    await snapshot_platform(hass, entity_registry, snapshot, init_integration.entry_id)


async def test_status_icon_follows_status(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A probe's status icon changes with its status."""
    pit = entity_id(hass, "sensor", "pit_status")
    assert hass.states.get(pit).state == "high"

    mock_cyberq_wifi.set_value("COOK_STATUS", 0)
    await async_poll(hass, freezer)
    assert hass.states.get(pit).state == "ok"
    assert hass.states.get(pit).attributes["icon"] == "mdi:fire"

    mock_cyberq_wifi.set_value("COOK_STATUS", 1)
    await async_poll(hass, freezer)
    assert hass.states.get(pit).attributes["icon"] == "mdi:thermometer-high"


async def test_status_icon_at_setup(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A probe's status icon is set when the entity is added."""
    pit = entity_id(hass, "sensor", "pit_status")
    assert hass.states.get(pit).attributes["icon"] == "mdi:thermometer-high"


async def test_missing_key_skips_sensor(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    entity_registry: er.EntityRegistry,
) -> None:
    """A value the device doesn't report skips its sensor (#136)."""
    status = mock_cyberq_wifi.pages["status.xml"]
    mock_cyberq_wifi.pages["status.xml"] = status.replace(
        "<TIMER_CURR>00:00:00</TIMER_CURR>", ""
    )

    await async_setup_integration(hass, mock_config_entry, [Platform.SENSOR])

    assert entity_registry.async_get_entity_id(
        "sensor", "cyberq", f"{DEVICE_NAME}_fan_speed"
    )
    assert not entity_registry.async_get_entity_id(
        "sensor", "cyberq", f"{DEVICE_NAME}_timer_curr"
    )


async def test_timer_in_seconds(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The time left is a duration in seconds."""
    timer = entity_id(hass, "sensor", "timer_curr")
    assert hass.states.get(timer).state == "0"

    mock_cyberq_wifi.set_raw("TIMER_CURR", "01:30:05")
    await async_poll(hass, freezer)
    assert hass.states.get(timer).state == "5405"
