"""Tests for the reboot button."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import aiohttp
import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import SERVICE_PRESS
from homeassistant.const import (
    ATTR_DEVICE_ID,
    ATTR_ENTITY_ID,
    STATE_UNAVAILABLE,
    Platform,
)
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)
from syrupy.assertion import SnapshotAssertion

from custom_components.cyberq.const import (
    ATTR_SECONDS,
    ATTR_STAGE,
    DOMAIN,
    EVENT_REBOOT,
    REBOOT_GRACE,
    STAGE_BACK,
    STAGE_NOT_SEEN,
    STAGE_REQUESTED,
    UNAVAILABLE_AFTER,
)
from custom_components.cyberq.logbook import async_describe_events

from .conftest import (
    DEVICE_NAME,
    WIFI_SERIAL,
    FakeCyberq,
    async_poll,
    entity_id,
    load_page,
)


@pytest.fixture
def platforms() -> list[Platform]:
    """Set up the button, and a sensor to watch availability."""
    return [Platform.BUTTON, Platform.SENSOR]


async def _press(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: entity_id(hass, "button", "reboot")},
        blocking=True,
    )


@pytest.mark.parametrize("model", ["wifi", "cloud"])
def test_reboot_page_confirms_with_booting(model: str) -> None:
    """reboot.htm only asks; its Yes button posts RESET_CPU to booting.htm."""
    page = load_page(model, "reboot.htm")
    yes = re.search(r'<form action="booting.htm"\s+method="post">(.*?)</form>', page)
    assert yes is not None
    assert re.search(r'name="RESET_CPU" value="1"', yes.group(1))


async def test_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Each CyberQ has a reboot button."""
    entries = er.async_entries_for_config_entry(
        entity_registry, init_integration.entry_id
    )
    button = next(entry for entry in entries if entry.domain == BUTTON_DOMAIN)
    assert button == snapshot(name=f"{button.entity_id}-entry")
    assert hass.states.get(button.entity_id) == snapshot(
        name=f"{button.entity_id}-state"
    )


async def test_press_reboots(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Pressing posts the confirmation, and the config is read again after."""
    configs = mock_cyberq_wifi.gets("config.xml")

    await _press(hass)

    assert mock_cyberq_wifi.posts == [("booting.htm", {"RESET_CPU": "1"})]
    await async_poll(hass, freezer)
    assert mock_cyberq_wifi.gets("config.xml") == configs + 1


async def test_reboot_keeps_entities_available(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A reboot longer than the usual grace doesn't make entities unavailable."""
    fan = entity_id(hass, "sensor", "fan_speed")
    await _press(hass)
    mock_cyberq_wifi.error = aiohttp.ClientError()

    freezer.tick(UNAVAILABLE_AFTER * 2)
    await async_poll(hass, freezer)
    assert hass.states.get(fan).state == "0"

    freezer.tick(REBOOT_GRACE)
    await async_poll(hass, freezer)
    assert hass.states.get(fan).state == STATE_UNAVAILABLE


async def test_press_failure(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
) -> None:
    """A reboot request that fails raises a translated error."""
    mock_cyberq_wifi.error = aiohttp.ClientError("refused")

    with pytest.raises(HomeAssistantError) as exc_info:
        await _press(hass)

    assert exc_info.value.translation_key == "reboot_failed"
    assert exc_info.value.translation_placeholders == {"error": "refused"}


def _stages(events: list[Event]) -> list[tuple[str, int | None]]:
    return [(event.data[ATTR_STAGE], event.data.get(ATTR_SECONDS)) for event in events]


async def test_reboot_events(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    device_registry: dr.DeviceRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The device is back once it answers after having stopped."""
    events = async_capture_events(hass, EVENT_REBOOT)
    device = device_registry.async_get_device(identifiers={(DOMAIN, WIFI_SERIAL)})
    assert device is not None

    await _press(hass)
    assert _stages(events) == [(STAGE_REQUESTED, None)]
    assert events[0].data[ATTR_DEVICE_ID] == device.id

    # It still answers for a few seconds after the request.
    await async_poll(hass, freezer)
    mock_cyberq_wifi.error = aiohttp.ClientError()
    await async_poll(hass, freezer)
    assert len(events) == 1

    mock_cyberq_wifi.error = None
    await async_poll(hass, freezer)
    assert _stages(events) == [(STAGE_REQUESTED, None), (STAGE_BACK, 15)]
    assert events[1].data[ATTR_DEVICE_ID] == device.id


async def test_press_during_reboot_does_nothing(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
) -> None:
    """A second press while rebooting doesn't send another request."""
    events = async_capture_events(hass, EVENT_REBOOT)
    await _press(hass)
    await _press(hass)

    assert mock_cyberq_wifi.posts == [("booting.htm", {"RESET_CPU": "1"})]
    assert len(events) == 1


async def test_reboot_not_seen(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A device that never stops answering is reported, and can reboot again."""
    events = async_capture_events(hass, EVENT_REBOOT)
    await _press(hass)

    await async_poll(hass, freezer)
    assert len(events) == 1
    freezer.tick(REBOOT_GRACE)
    await async_poll(hass, freezer)
    assert _stages(events) == [(STAGE_REQUESTED, None), (STAGE_NOT_SEEN, None)]

    await _press(hass)
    assert len(mock_cyberq_wifi.posts) == 2


async def test_reboot_event_without_device(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
) -> None:
    """The event still fires if the device isn't in the registry."""
    events = async_capture_events(hass, EVENT_REBOOT)
    with patch(
        "custom_components.cyberq.coordinator.dr.async_entries_for_config_entry",
        return_value=[],
    ):
        await _press(hass)
    assert events[0].data[ATTR_DEVICE_ID] is None


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({ATTR_STAGE: STAGE_REQUESTED}, "reboot requested"),
        ({ATTR_STAGE: STAGE_BACK, ATTR_SECONDS: 62}, "back online after 62 seconds"),
        (
            {ATTR_STAGE: STAGE_NOT_SEEN},
            "reboot requested, but it didn't stop answering",
        ),
    ],
)
async def test_logbook_messages(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    data: dict[str, Any],
    message: str,
) -> None:
    """The logbook names the device and describes the stage."""
    described: dict[str, Callable[[Event], dict[str, str]]] = {}
    async_describe_events(
        hass, lambda _domain, event, describe: described.update({event: describe})
    )
    device = device_registry.async_get_device(identifiers={(DOMAIN, WIFI_SERIAL)})
    assert device is not None

    entry = described[EVENT_REBOOT](
        Event(EVENT_REBOOT, {ATTR_DEVICE_ID: device.id, **data})
    )
    assert entry == {"name": DEVICE_NAME, "message": message}

    unknown = described[EVENT_REBOOT](
        Event(EVENT_REBOOT, {ATTR_DEVICE_ID: None, **data})
    )
    assert unknown["name"] == "CyberQ"
