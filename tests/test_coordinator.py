"""Tests for polling the device."""

from __future__ import annotations

import aiohttp
import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.cyberq.const import UNAVAILABLE_AFTER

from .conftest import FakeCyberq, async_poll, entity_id, load_page


async def async_poll_after_outage(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Poll once the device has failed for longer than the grace period."""
    freezer.tick(UNAVAILABLE_AFTER)
    await async_poll(hass, freezer)


@pytest.fixture
def platforms() -> list[Platform]:
    """Set up only the sensor platform."""
    return [Platform.SENSOR]


async def test_poll_updates_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A changed value shows up on the next poll."""
    fan = entity_id(hass, "sensor", "fan_speed")
    assert hass.states.get(fan).state == "0"

    mock_cyberq_wifi.set_value("OUTPUT_PERCENT", 42)
    await async_poll(hass, freezer)

    assert hass.states.get(fan).state == "42"


@pytest.mark.parametrize(
    "error", [TimeoutError(), aiohttp.ClientError(), ConnectionError()]
)
async def test_short_outage_stays_available(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    freezer: FrozenDateTimeFactory,
    error: Exception,
) -> None:
    """A few failed polls keep the last values instead of going unavailable."""
    fan = entity_id(hass, "sensor", "fan_speed")

    mock_cyberq_wifi.error = error
    for _ in range(3):
        await async_poll(hass, freezer)
        assert hass.states.get(fan).state == "0"

    mock_cyberq_wifi.error = None
    mock_cyberq_wifi.set_value("OUTPUT_PERCENT", 42)
    await async_poll(hass, freezer)
    assert hass.states.get(fan).state == "42"


@pytest.mark.parametrize(
    "error", [TimeoutError(), aiohttp.ClientError(), ConnectionError()]
)
async def test_poll_failure_and_recovery(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    freezer: FrozenDateTimeFactory,
    error: Exception,
) -> None:
    """Entities go unavailable once the device fails for a minute, then recover."""
    fan = entity_id(hass, "sensor", "fan_speed")

    mock_cyberq_wifi.error = error
    await async_poll(hass, freezer)
    assert hass.states.get(fan).state == "0"
    await async_poll_after_outage(hass, freezer)
    assert hass.states.get(fan).state == STATE_UNAVAILABLE

    mock_cyberq_wifi.error = None
    await async_poll(hass, freezer)
    assert hass.states.get(fan).state == "0"


async def test_poll_invalid_xml(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Invalid XML from the device is a failed update, not a crash."""
    fan = entity_id(hass, "sensor", "fan_speed")

    mock_cyberq_wifi.pages["config.xml"] = load_page("wifi", "config_invalid.xml")
    await async_poll_after_outage(hass, freezer)
    assert hass.states.get(fan).state == STATE_UNAVAILABLE
