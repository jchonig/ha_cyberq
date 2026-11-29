"""Tests for the number platform."""

from __future__ import annotations

import pytest
from homeassistant.components.number import (
    ATTR_VALUE,
    SERVICE_SET_VALUE,
)
from homeassistant.components.number import (
    DOMAIN as NUMBER_DOMAIN,
)
from homeassistant.const import (
    ATTR_DEVICE_CLASS,
    ATTR_ENTITY_ID,
    ATTR_UNIT_OF_MEASUREMENT,
    Platform,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from .conftest import FakeCyberq, async_setup_integration, entity_id

pytestmark = pytest.mark.usefixtures("entity_registry_enabled_by_default")


@pytest.fixture
def platforms() -> list[Platform]:
    """Set up only the number platform."""
    return [Platform.NUMBER]


@pytest.mark.usefixtures("us_customary_units")
async def test_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """The numbers match the WiFi capture."""
    await snapshot_platform(hass, entity_registry, snapshot, init_integration.entry_id)


@pytest.mark.usefixtures("us_customary_units")
async def test_set_value(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
) -> None:
    """A new value is posted to its page and shows up right away."""
    hold = entity_id(hass, "number", "cook_hold")

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: hold, ATTR_VALUE: 225},
        blocking=True,
    )

    assert mock_cyberq_wifi.posts == [("control.htm", {"COOKHOLD": 225})]
    assert hass.states.get(hold).state == "225.0"


@pytest.mark.parametrize(
    ("key", "value", "field", "state"),
    [
        ("cook_propband", 25, "PROPBAND", "25.0"),
        ("cook_cyctime", 8, "CYCTIME", "8"),
    ],
)
async def test_set_control_value(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    key: str,
    value: int,
    field: str,
    state: str,
) -> None:
    """
    Proportional band and cycle time are set on the control page.

    The WiFi ignored them posted to index.htm as COOK_PROPBAND and
    COOK_CYCTIME; its form posts PROPBAND and CYCTIME to control.htm.
    """
    entity = entity_id(hass, "number", key)

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: entity, ATTR_VALUE: value},
        blocking=True,
    )

    assert mock_cyberq_wifi.posts == [("control.htm", {field: value})]
    assert mock_cyberq_wifi.ignored == []
    assert hass.states.get(entity).state == state


@pytest.mark.usefixtures("us_customary_units")
async def test_differences_in_degrees(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
) -> None:
    """
    The device reports differences in tenths and takes whole degrees.

    In the capture, 300 and 270 are 30.0 and 27.0 degrees F.
    """
    alarmdev = entity_id(hass, "number", "alarmdev")
    assert hass.states.get(entity_id(hass, "number", "cook_propband")).state == "30.0"
    assert hass.states.get(alarmdev).state == "27.0"

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: alarmdev, ATTR_VALUE: 20},
        blocking=True,
    )

    assert mock_cyberq_wifi.posts == [("control.htm", {"ALARMDEV": 20})]
    assert hass.states.get(alarmdev).state == "20.0"


async def test_differences_are_not_converted(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
) -> None:
    """
    Temperature differences stay in degrees F with metric units (#134).

    The hold temperature is absolute, so it is converted.
    """
    hass.config.units = METRIC_SYSTEM
    await async_setup_integration(hass, mock_config_entry, [Platform.NUMBER])

    for key in ("cook_propband", "alarmdev"):
        attributes = hass.states.get(entity_id(hass, "number", key)).attributes
        assert ATTR_DEVICE_CLASS not in attributes
        assert attributes[ATTR_UNIT_OF_MEASUREMENT] == UnitOfTemperature.FAHRENHEIT

    hold = hass.states.get(entity_id(hass, "number", "cook_hold"))
    assert hold.attributes[ATTR_UNIT_OF_MEASUREMENT] == UnitOfTemperature.CELSIUS
    assert float(hold.state) == pytest.approx(93.3, abs=0.1)
