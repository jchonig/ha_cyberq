"""Tests for the select platform."""

from __future__ import annotations

import copy
import re

import pytest
from homeassistant.components.select import (
    ATTR_OPTION,
    SERVICE_SELECT_OPTION,
)
from homeassistant.components.select import (
    DOMAIN as SELECT_DOMAIN,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    snapshot_platform,
)
from syrupy.assertion import SnapshotAssertion

from custom_components.cyberq.const import DOMAIN

from .conftest import CLOUD_SERIAL, FakeCyberq, async_setup_integration, entity_id

pytestmark = pytest.mark.usefixtures("entity_registry_enabled_by_default")


@pytest.fixture
def platforms() -> list[Platform]:
    """Set up only the select platform."""
    return [Platform.SELECT]


async def test_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """The selects match the WiFi capture."""
    await snapshot_platform(hass, entity_registry, snapshot, init_integration.entry_id)


async def test_select_option(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
) -> None:
    """The option's index is posted and the option shows up right away."""
    ramp = entity_id(hass, "select", "cook_ramp")

    await hass.services.async_call(
        SELECT_DOMAIN,
        SERVICE_SELECT_OPTION,
        {ATTR_ENTITY_ID: ramp, ATTR_OPTION: "Food 1"},
        blocking=True,
    )

    assert mock_cyberq_wifi.posts == [("control.htm", {"COOK_RAMP": 1})]
    assert hass.states.get(ramp).state == "Food 1"


async def test_missing_value(
    hass: HomeAssistant,
    cloud_config_entry: MockConfigEntry,
    mock_cyberq_cloud: FakeCyberq,
    entity_registry: er.EntityRegistry,
) -> None:
    """A select the device doesn't report is unknown, at setup and later."""
    page = mock_cyberq_cloud.pages["control.htm"]
    mock_cyberq_cloud.pages["control.htm"] = re.sub(
        r"document\.mainForm\.TIMEOUT_ACTION\.[^\r]*", "", page
    )
    await async_setup_integration(hass, cloud_config_entry, [Platform.SELECT])

    def state(key: str) -> str:
        found = entity_registry.async_get_entity_id(
            "select", DOMAIN, f"CyberQ {CLOUD_SERIAL}_{key}"
        )
        assert found is not None
        return hass.states.get(found).state

    assert state("timeout_action") == STATE_UNKNOWN
    assert state("cook_ramp") != STATE_UNKNOWN

    coordinator = cloud_config_entry.runtime_data
    data = copy.deepcopy(coordinator.data)
    del data.sensors["COOK_RAMP"]
    coordinator.async_set_updated_data(data)
    await hass.async_block_till_done()
    assert state("cook_ramp") == STATE_UNKNOWN
