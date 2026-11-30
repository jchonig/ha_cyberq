"""
Cyberq implementation of temperature probes as climate devices.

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

from __future__ import annotations

import logging
from typing import Any, Final

from homeassistant.components.climate import (
    ENTITY_ID_FORMAT,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import PRECISION_TENTHS, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import async_generate_entity_id
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import CyberqConfigEntry, CyberqDataUpdateCoordinator
from .const import STATUS_ICONS
from .cyberq import CYBERQ_SENSORS

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CyberqConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the CyberQ probe thermostats."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            CyberqClimate(
                coordinator,
                cyberq_name_key="COOK_NAME",
                cyberq_temp_key="COOK_TEMP",
                cyberq_setpoint_key="COOK_SET",
                cyberq_status_key="COOK_STATUS",
                cyberq_output_key="OUTPUT_PERCENT",
                prefix="pit",
                translation_placeholders={"cook_name": "Pit"},
            ),
            CyberqClimate(
                coordinator,
                cyberq_name_key="FOOD1_NAME",
                cyberq_temp_key="FOOD1_TEMP",
                cyberq_setpoint_key="FOOD1_SET",
                cyberq_status_key="FOOD1_STATUS",
                prefix="food1",
                translation_placeholders={"cook_name": "Food 1"},
            ),
            CyberqClimate(
                coordinator,
                cyberq_name_key="FOOD2_NAME",
                cyberq_temp_key="FOOD2_TEMP",
                cyberq_setpoint_key="FOOD2_SET",
                cyberq_status_key="FOOD2_STATUS",
                prefix="food2",
                translation_placeholders={"cook_name": "Food 2"},
            ),
            CyberqClimate(
                coordinator,
                cyberq_name_key="FOOD3_NAME",
                cyberq_temp_key="FOOD3_TEMP",
                cyberq_setpoint_key="FOOD3_SET",
                cyberq_status_key="FOOD3_STATUS",
                prefix="food3",
                translation_placeholders={"cook_name": "Food 3"},
            ),
        ]
    )


class CyberqClimate(CoordinatorEntity[CyberqDataUpdateCoordinator], ClimateEntity):
    """A CyberQ temperature probe as a thermostat."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_hvac_action = None
    _attr_hvac_mode = HVACMode.HEAT
    _attr_hvac_modes: Final = (HVACMode.HEAT,)
    _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
    _attr_precision = PRECISION_TENTHS
    _attr_temperature_unit = UnitOfTemperature.FAHRENHEIT

    def __init__(
        self,
        coordinator: CyberqDataUpdateCoordinator,
        prefix: str,
        translation_placeholders: dict[str, str],
        cyberq_name_key: str,
        cyberq_temp_key: str,
        cyberq_setpoint_key: str,
        cyberq_status_key: str,
        cyberq_output_key: str | None = None,
    ) -> None:
        """Initialize the climate device."""
        super().__init__(coordinator)
        self._attr_device_info = coordinator.device_info
        self._cyberq_name_key = cyberq_name_key
        self._cyberq_temp_key = cyberq_temp_key
        self._cyberq_setpoint_key = cyberq_setpoint_key
        self._cyberq_status_key = cyberq_status_key
        self._cyberq_output_key = cyberq_output_key
        self._attr_translation_key = "probe"
        self._attr_translation_placeholders = translation_placeholders
        self._attr_max_temp = float(
            str(CYBERQ_SENSORS[self._cyberq_setpoint_key].max_value)
        )
        self._attr_min_temp = float(
            str(CYBERQ_SENSORS[self._cyberq_setpoint_key].min_value)
        )

        self._update_sub()
        self._attr_unique_id = f"{self.coordinator.device_info['name']}_{prefix}_probe"
        self.entity_id = async_generate_entity_id(
            ENTITY_ID_FORMAT, self.unique_id, hass=coordinator.hass
        )

    def _update_sub(self) -> None:
        self._attr_target_temperature = float(
            getattr(self.coordinator.data, self._cyberq_setpoint_key).value
        )

        try:
            self._attr_current_temperature = float(
                getattr(self.coordinator.data, self._cyberq_temp_key).value
            )
        except ValueError:
            self._attr_current_temperature = None
        status = getattr(self.coordinator.data, self._cyberq_status_key)
        # The controller is heat-only, so the mode stays HEAT. Only the
        # pit drives the fan; food probes just measure and have no action.
        if self._cyberq_output_key is not None:
            if status.value == "shutdown":
                self._attr_hvac_action = HVACAction.OFF
            elif getattr(self.coordinator.data, self._cyberq_output_key).value > 0:
                self._attr_hvac_action = HVACAction.HEATING
            else:
                self._attr_hvac_action = HVACAction.IDLE
        self._attr_icon = STATUS_ICONS[status.index]

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator.."""
        self._update_sub()
        self.async_write_ha_state()

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set new target temperature."""
        await self.coordinator.cyberq.async_set(
            self._cyberq_setpoint_key, kwargs["temperature"]
        )
        await self.coordinator.async_request_refresh()
        self.async_write_ha_state()
