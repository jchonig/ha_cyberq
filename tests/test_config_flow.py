"""Tests for the config flow."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.cyberq.const import DOMAIN

from .conftest import (
    CLOUD_SERIAL,
    HOST,
    PORT,
    WIFI_SERIAL,
    FakeCyberq,
    load_page,
)

USER_INPUT = {CONF_HOST: HOST, CONF_PORT: PORT}


@pytest.fixture(autouse=True)
def mock_setup_entry() -> Generator[AsyncMock]:
    """Don't set up the entry the flow creates."""
    with patch(
        "custom_components.cyberq.async_setup_entry", return_value=True
    ) as mock_setup:
        yield mock_setup


async def test_user_flow(
    hass: HomeAssistant,
    mock_cyberq_wifi: FakeCyberq,
    mock_setup_entry: AsyncMock,
) -> None:
    """The user enters a host and gets an entry named after it."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == HOST
    assert result["data"] == USER_INPUT
    assert result["result"].unique_id == WIFI_SERIAL
    assert len(mock_setup_entry.mock_calls) == 1


async def test_user_flow_cloud(
    hass: HomeAssistant, mock_cyberq_cloud: FakeCyberq
) -> None:
    """A CyberQ Cloud gets an entry with the serial from its MAC."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == CLOUD_SERIAL


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (aiohttp.ClientError(), "cannot_connect"),
        (TimeoutError(), "cannot_connect"),
        (RuntimeError(), "unknown"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant,
    mock_cyberq_wifi: FakeCyberq,
    error: Exception,
    reason: str,
) -> None:
    """Errors are shown on the form, and the user can try again (#137)."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    mock_cyberq_wifi.error = error
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": reason}

    mock_cyberq_wifi.error = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_invalid_xml(
    hass: HomeAssistant, mock_cyberq_wifi: FakeCyberq
) -> None:
    """
    Invalid XML gets its own error (#137).

    In #57, an unescaped character in the email settings made config.xml
    invalid.
    """
    mock_cyberq_wifi.pages["config.xml"] = load_page("wifi", "config_invalid.xml")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_response"}

    mock_cyberq_wifi.pages["config.xml"] = load_page("wifi", "config.xml")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_timeout_is_bounded(
    hass: HomeAssistant, mock_cyberq_wifi: FakeCyberq
) -> None:
    """A device that never answers times out instead of hanging (#137)."""

    async def hang(*_args: object) -> None:
        await asyncio.Event().wait()

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    # Shorten the 20 s timeout so the test doesn't wait for it.
    with (
        patch(
            "custom_components.cyberq.config_flow.timeout",
            side_effect=lambda _delay: asyncio.timeout(0.01),
        ),
        patch(
            "custom_components.cyberq.config_flow.CyberqDevice.async_update",
            side_effect=hang,
        ),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], USER_INPUT
        )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_already_configured(
    hass: HomeAssistant,
    mock_cyberq_wifi: FakeCyberq,
    mock_config_entry: MockConfigEntry,
) -> None:
    """A device that is already set up is not added twice."""
    mock_config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
