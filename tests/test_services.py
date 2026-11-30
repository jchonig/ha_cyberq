"""Tests for the service actions."""

from __future__ import annotations

from types import SimpleNamespace

import aiohttp
import pytest
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.cyberq.const import DOMAIN
from custom_components.cyberq.services import SERVICE_RESET_COOK, _config_entry_ids

from .conftest import WIFI_SERIAL, FakeCyberq


def _device_id(device_registry: dr.DeviceRegistry) -> str:
    device = device_registry.async_get_device(identifiers={(DOMAIN, WIFI_SERIAL)})
    assert device is not None
    return device.id


async def test_reset_cook(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Names go back to their defaults and the ramp is turned off."""
    await hass.services.async_call(
        DOMAIN,
        SERVICE_RESET_COOK,
        {ATTR_DEVICE_ID: _device_id(device_registry)},
        blocking=True,
    )

    assert mock_cyberq_wifi.posts == [
        (
            "index.htm",
            {
                "COOK_NAME": "Cook",
                "FOOD1_NAME": "Food1",
                "FOOD2_NAME": "Food2",
                "FOOD3_NAME": "Food3",
            },
        ),
        ("control.htm", {"COOK_RAMP": 0}),
    ]
    data = init_integration.runtime_data.data
    assert data.COOK_NAME.value == "Cook"


async def test_reset_cook_write_failure(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    device_registry: dr.DeviceRegistry,
) -> None:
    """A failed write is reported to the caller."""
    mock_cyberq_wifi.error = aiohttp.ClientError("refused")
    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_RESET_COOK,
            {ATTR_DEVICE_ID: _device_id(device_registry)},
            blocking=True,
        )
    assert exc_info.value.translation_key == "write_failed"


async def test_reset_cook_unknown_device(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A device ID that isn't a CyberQ is rejected."""
    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(
            DOMAIN, SERVICE_RESET_COOK, {ATTR_DEVICE_ID: "bogus"}, blocking=True
        )
    assert exc_info.value.translation_key == "device_not_found"


async def test_reset_cook_other_integration(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """A device of another integration is rejected."""
    other = MockConfigEntry(domain="other")
    other.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=other.entry_id, identifiers={("other", "1")}
    )

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(
            DOMAIN, SERVICE_RESET_COOK, {ATTR_DEVICE_ID: device.id}, blocking=True
        )
    assert exc_info.value.translation_key == "device_not_found"


async def test_reset_cook_device_not_loaded(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """A CyberQ whose entry is unloaded is rejected."""
    device_id = _device_id(device_registry)
    await hass.config_entries.async_unload(init_integration.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(
            DOMAIN, SERVICE_RESET_COOK, {ATTR_DEVICE_ID: device_id}, blocking=True
        )
    assert exc_info.value.translation_key == "device_not_loaded"


def test_config_entry_ids() -> None:
    """A device's single config_entry_id is used when it has one."""
    assert _config_entry_ids(SimpleNamespace(config_entry_id="a")) == ("a",)
    assert _config_entry_ids(SimpleNamespace(config_entries={"b"})) == {"b"}
