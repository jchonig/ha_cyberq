"""
Coordinator for CyberQ integration.

MIT License

Copyright (c) 2024 Jeffrey C Honig

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

import logging
from asyncio import timeout
from datetime import datetime
from xml.parsers.expat import ExpatError

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_SECONDS,
    ATTR_STAGE,
    DOMAIN,
    EVENT_REBOOT,
    REBOOT_GRACE,
    STAGE_BACK,
    STAGE_NOT_SEEN,
    STAGE_REQUESTED,
    UNAVAILABLE_AFTER,
    UPDATE_INTERVAL,
)
from .cyberq import CyberqDevice, CyberqSensors

_LOGGER = logging.getLogger(__name__)


class CyberqDataUpdateCoordinator(DataUpdateCoordinator[CyberqSensors]):
    """Class to manage fetching Cyberq data from the controller."""

    device_info: DeviceInfo

    config_entry: ConfigEntry

    def __init__(
        self, hass: HomeAssistant, config_entry: ConfigEntry, cyberq: CyberqDevice
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
            always_update=False,
        )
        self.cyberq = cyberq
        self._last_success: datetime | None = None
        # Set while a requested reboot is in progress.
        self._reboot_started: datetime | None = None
        self._rebooting_until: datetime | None = None
        self._reboot_seen_down = False

    @property
    def rebooting(self) -> bool:
        """Return whether a requested reboot hasn't finished yet."""
        return self._reboot_started is not None

    async def async_reboot(self) -> None:
        """
        Reboot the device, keeping the last data until it's back.

        A request while a reboot is in progress does nothing.
        """
        if self.rebooting:
            return
        await self.cyberq.async_reboot()
        now = dt_util.utcnow()
        self._reboot_started = now
        self._rebooting_until = now + REBOOT_GRACE
        self._reboot_seen_down = False
        self._fire_reboot_event(STAGE_REQUESTED)

    def _fire_reboot_event(self, stage: str, **data: int) -> None:
        # Each config entry has one device.
        devices = dr.async_entries_for_config_entry(
            dr.async_get(self.hass), self.config_entry.entry_id
        )
        self.hass.bus.async_fire(
            EVENT_REBOOT,
            {
                ATTR_DEVICE_ID: devices[0].id if devices else None,
                ATTR_STAGE: stage,
                **data,
            },
        )

    def _reboot_poll(self, *, answered: bool) -> None:
        """
        Track a requested reboot.

        The device keeps answering for a few seconds after the request,
        so it's back once it answers after having stopped.
        """
        if self._reboot_started is None:
            return
        now = dt_util.utcnow()
        if not answered:
            self._reboot_seen_down = True
            return
        if self._reboot_seen_down:
            seconds = round((now - self._reboot_started).total_seconds())
            self._fire_reboot_event(STAGE_BACK, **{ATTR_SECONDS: seconds})
        elif self._rebooting_until is not None and now >= self._rebooting_until:
            self._fire_reboot_event(STAGE_NOT_SEEN)
        else:
            return
        self._reboot_started = None
        self._rebooting_until = None

    async def _async_update_data(self) -> CyberqSensors:
        """Update data via library."""
        try:
            async with timeout(20):
                data = await self.cyberq.async_update()
                _LOGGER.debug("%s", data)
        except (
            TimeoutError,
            ExpatError,
            ConnectionError,
            aiohttp.ClientError,
        ) as error:
            self._reboot_poll(answered=False)
            if self.data is not None and self._in_grace():
                # Keep the last data through a short outage or a reboot.
                _LOGGER.debug("Poll failed, keeping the last data: %r", error)
                return self.data
            raise UpdateFailed(error) from error
        self._last_success = dt_util.utcnow()
        self._reboot_poll(answered=True)
        return data

    def _in_grace(self) -> bool:
        """Return whether a failed poll should keep the last data."""
        now = dt_util.utcnow()
        if self._rebooting_until is not None and now < self._rebooting_until:
            return True
        return (
            self._last_success is not None
            and now - self._last_success < UNAVAILABLE_AFTER
        )
