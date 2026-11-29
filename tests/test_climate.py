"""Tests for the climate platform."""

from __future__ import annotations

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_ACTION,
    ATTR_HVAC_MODES,
    SERVICE_SET_TEMPERATURE,
    HVACAction,
    HVACMode,
)
from homeassistant.components.climate import (
    DOMAIN as CLIMATE_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from .conftest import FakeCyberqWifi, async_poll, entity_id

pytestmark = pytest.mark.usefixtures("us_customary_units")


@pytest.fixture
def platforms() -> list[Platform]:
    """Set up only the climate platform."""
    return [Platform.CLIMATE]


async def test_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """The probes match the WiFi capture."""
    await snapshot_platform(hass, entity_registry, snapshot, init_integration.entry_id)


async def test_mode_is_always_heat(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """
    Every probe reports HEAT, its only mode (#138).

    In the capture the pit setpoint is low and food 2 is in error, which
    used to report the unsupported OFF mode.
    """
    for key in ("pit_probe", "food1_probe", "food2_probe", "food3_probe"):
        state = hass.states.get(entity_id(hass, "climate", key))
        assert state.state == HVACMode.HEAT
        assert list(state.attributes[ATTR_HVAC_MODES]) == [HVACMode.HEAT]


async def test_pit_action_follows_fan(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberqWifi,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The pit is idle with the fan off, heating with it on, off on shutdown."""
    pit = entity_id(hass, "climate", "pit_probe")
    assert hass.states.get(pit).attributes[ATTR_HVAC_ACTION] == HVACAction.IDLE

    mock_cyberq_wifi.set_value("OUTPUT_PERCENT", 60)
    await async_poll(hass, freezer)
    assert hass.states.get(pit).attributes[ATTR_HVAC_ACTION] == HVACAction.HEATING

    mock_cyberq_wifi.set_value("COOK_STATUS", 7)
    await async_poll(hass, freezer)
    state = hass.states.get(pit)
    assert state.attributes[ATTR_HVAC_ACTION] == HVACAction.OFF
    assert state.state == HVACMode.HEAT


async def test_food_probe_has_no_action(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Food probes only measure, so they have no action (#138)."""
    state = hass.states.get(entity_id(hass, "climate", "food1_probe"))
    assert state.attributes.get(ATTR_HVAC_ACTION) is None
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 83.0


async def test_open_probe_has_no_temperature(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A probe that isn't plugged in has no current temperature."""
    state = hass.states.get(entity_id(hass, "climate", "food2_probe"))
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] is None


async def test_set_temperature(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberqWifi,
) -> None:
    """
    A new setpoint is posted and shows up right away (#133).

    status.xml doesn't change, so the entity only updates if the set
    didn't write into the coordinator's data in place.
    """
    pit = entity_id(hass, "climate", "pit_probe")

    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_TEMPERATURE,
        {ATTR_ENTITY_ID: pit, ATTR_TEMPERATURE: 250},
        blocking=True,
    )

    assert mock_cyberq_wifi.posts == [("index.htm", {"COOK_SET": 250})]
    assert hass.states.get(pit).attributes[ATTR_TEMPERATURE] == 250.0
