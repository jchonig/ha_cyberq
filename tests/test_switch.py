"""Tests for the switch platform."""

from __future__ import annotations

import copy

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from .conftest import FakeCyberqWifi, async_poll, entity_id

# All switches are disabled by default; enabling them used to raise
# AttributeError when their state was first written (#132).
pytestmark = pytest.mark.usefixtures("entity_registry_enabled_by_default")


@pytest.fixture
def platforms() -> list[Platform]:
    """Set up only the switch platform."""
    return [Platform.SWITCH]


async def test_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """The switches match the WiFi capture (#132)."""
    await snapshot_platform(hass, entity_registry, snapshot, init_integration.entry_id)


async def test_turn_off_and_on(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberqWifi,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Turning a switch off and on posts the value and refreshes (#132)."""
    beeps = entity_id(hass, "switch", "Key Beeps")
    assert hass.states.get(beeps).state == STATE_ON

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: beeps}, blocking=True
    )
    assert mock_cyberq_wifi.posts[-1] == ("system.htm", {"KEY_BEEPS": 0})
    assert hass.states.get(beeps).state == STATE_OFF

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: beeps}, blocking=True
    )
    assert mock_cyberq_wifi.posts[-1] == ("system.htm", {"KEY_BEEPS": 1})
    # A second refresh request within 10 s waits for the debouncer.
    await async_poll(hass, freezer)
    assert hass.states.get(beeps).state == STATE_ON


async def test_missing_value_is_unavailable(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A switch whose value the device stops reporting is unavailable (#132)."""
    beeps = entity_id(hass, "switch", "Key Beeps")
    coordinator = init_integration.runtime_data
    data = copy.deepcopy(coordinator.data)
    del data.sensors["KEY_BEEPS"]

    coordinator.async_set_updated_data(data)
    await hass.async_block_till_done()

    assert hass.states.get(beeps).state == STATE_UNAVAILABLE
