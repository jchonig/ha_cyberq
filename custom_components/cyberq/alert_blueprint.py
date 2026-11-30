"""
Install the CyberQ Alerts blueprint.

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

import hashlib
import logging
from pathlib import Path
from typing import Any, Final

from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.automation.helpers import async_get_blueprints
from homeassistant.components.blueprint import Blueprint
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration
from homeassistant.util import yaml as yaml_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

BLUEPRINT_FILE: Final = Path(__file__).parent / "blueprints" / "cyberq_alert.yaml"
# Where Home Assistant's import dialog puts it when imported from GitHub,
# under the automation blueprint folder.
BLUEPRINT_PATH: Final = "jchonig/cyberq_alert.yaml"

# The description's version line; the installer fills in the
# integration's version. A copy imported from GitHub keeps
# "development", like the repository's 0.0.0 manifest version.
VERSION_LINE: Final = "Version: development"
DEVELOPMENT_VERSION: Final = "0.0.0"

# The SHA-256 of each blueprint file the integration wrote. A file whose
# hash doesn't match was imported by hand or edited, and is left alone.
STORAGE_KEY: Final = f"{DOMAIN}.blueprints"
STORAGE_VERSION: Final = 1


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


async def async_install_blueprint(hass: HomeAssistant) -> None:
    """
    Install or update the alert blueprint.

    It's written only if it's missing, or if the file there is one the
    integration wrote and hasn't been changed since.
    """
    if "automation" not in hass.config.components:
        return
    try:
        await _async_install_blueprint(hass)
    except (HomeAssistantError, OSError) as error:
        _LOGGER.warning("Couldn't install the CyberQ Alerts blueprint: %s", error)


async def _async_install_blueprint(hass: HomeAssistant) -> None:
    blueprints = async_get_blueprints(hass)
    target = blueprints.blueprint_folder / BLUEPRINT_PATH

    def read() -> tuple[dict[str, Any], str | None]:
        bundled = yaml_util.load_yaml_dict(BLUEPRINT_FILE)
        current = target.read_text(encoding="utf-8") if target.exists() else None
        return bundled, current

    bundled, current = await hass.async_add_executor_job(read)
    version = str((await async_get_integration(hass, DOMAIN)).version)
    if version != DEVELOPMENT_VERSION:
        metadata = bundled["blueprint"]
        metadata["description"] = metadata["description"].replace(
            VERSION_LINE, f"Version: {version}"
        )
    blueprint = Blueprint(
        bundled,
        path=BLUEPRINT_PATH,
        expected_domain="automation",
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
    )
    text = blueprint.yaml()

    store: Store[dict[str, str]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
    written = await store.async_load() or {}

    if current is not None:
        if written.get(BLUEPRINT_PATH) != _sha256(current):
            _LOGGER.info(
                "Not updating blueprint %s: it wasn't installed by the CyberQ "
                "integration or has been changed",
                target,
            )
            return
        if current == text:
            return

    # Replacing a file reloads the automations that use it.
    await blueprints.async_add_blueprint(
        blueprint, BLUEPRINT_PATH, allow_override=current is not None
    )
    written[BLUEPRINT_PATH] = _sha256(text)
    await store.async_save(written)
    _LOGGER.info("Installed blueprint %s", target)
