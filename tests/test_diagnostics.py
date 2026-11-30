"""Tests for diagnostics."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from syrupy.assertion import SnapshotAssertion

from custom_components.cyberq.diagnostics import async_get_config_entry_diagnostics

from .conftest import HOST, WIFI_MAC, WIFI_SERIAL


async def test_diagnostics(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    snapshot: SnapshotAssertion,
) -> None:
    """Diagnostics show the device's values with identifiers redacted."""
    diagnostics = await async_get_config_entry_diagnostics(hass, init_integration)

    assert diagnostics == snapshot
    for value in (HOST, WIFI_MAC, WIFI_SERIAL):
        assert value not in str(diagnostics)
