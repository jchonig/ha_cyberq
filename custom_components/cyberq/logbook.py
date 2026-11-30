"""
Describe CyberQ events for the logbook.

MIT License

Copyright (c) 2026 Jeffrey C Honig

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

from __future__ import annotations

from collections.abc import Callable

from homeassistant.components.logbook import LOGBOOK_ENTRY_MESSAGE, LOGBOOK_ENTRY_NAME
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr

from .const import (
    ATTR_SECONDS,
    ATTR_STAGE,
    DOMAIN,
    EVENT_REBOOT,
    STAGE_BACK,
    STAGE_REQUESTED,
)


@callback
def async_describe_events(
    hass: HomeAssistant,
    async_describe_event: Callable[[str, str, Callable[[Event], dict[str, str]]], None],
) -> None:
    """Describe the reboot events."""

    @callback
    def async_describe_reboot(event: Event) -> dict[str, str]:
        device = dr.async_get(hass).async_get(event.data.get(ATTR_DEVICE_ID) or "")
        name = (device.name_by_user or device.name) if device else None
        stage = event.data.get(ATTR_STAGE)
        if stage == STAGE_REQUESTED:
            message = "reboot requested"
        elif stage == STAGE_BACK:
            message = f"back online after {event.data.get(ATTR_SECONDS)} seconds"
        else:
            message = "reboot requested, but it didn't stop answering"
        return {LOGBOOK_ENTRY_NAME: name or "CyberQ", LOGBOOK_ENTRY_MESSAGE: message}

    async_describe_event(DOMAIN, EVENT_REBOOT, async_describe_reboot)
