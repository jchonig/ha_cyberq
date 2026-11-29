"""Tests for the text platform."""

from __future__ import annotations

import pytest
from homeassistant.components.text import (
    ATTR_VALUE,
    SERVICE_SET_VALUE,
)
from homeassistant.components.text import (
    DOMAIN as TEXT_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from .conftest import FakeCyberqWifi, entity_id


@pytest.fixture
def platforms() -> list[Platform]:
    """Set up only the text platform."""
    return [Platform.TEXT]


async def test_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """The names match the WiFi capture."""
    await snapshot_platform(hass, entity_registry, snapshot, init_integration.entry_id)


async def test_set_value(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberqWifi,
) -> None:
    """A new name is posted and shows up right away (#133)."""
    probe1 = entity_id(hass, "text", "probe1_name")

    await hass.services.async_call(
        TEXT_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: probe1, ATTR_VALUE: "Ribs"},
        blocking=True,
    )

    assert mock_cyberq_wifi.posts == [("index.htm", {"FOOD1_NAME": "Ribs"})]
    assert hass.states.get(probe1).state == "Ribs"
