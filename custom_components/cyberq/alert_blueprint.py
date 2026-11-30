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
from typing import Final

from aiohttp import web
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.automation.helpers import async_get_blueprints
from homeassistant.components.blueprint import Blueprint
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.http import KEY_HASS
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration
from homeassistant.util import yaml as yaml_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

BLUEPRINT_FILE: Final = Path(__file__).parent / "blueprints" / "cyberq_alert.yaml"
# Where Home Assistant's import dialog puts it when imported from GitHub,
# under the automation blueprint folder.
BLUEPRINT_PATH: Final = "jchonig/cyberq_alert.yaml"

# The integration serves the blueprint it installs here, and the installed
# copy's source_url points here, so tools that compare a blueprint with
# its source (Spook's blueprint updates) compare it with this integration.
BLUEPRINT_URL: Final = f"/api/{DOMAIN}/blueprint/cyberq_alert.yaml"

# The description's version line. The installed and served copies say
# the integration's version; a copy imported from GitHub, or from a
# development build (manifest version 0.0.0), says "development".
VERSION_LINE: Final = "Version: development"
DEVELOPMENT_VERSION: Final = "0.0.0"

# The SHA-256 of each blueprint file the integration wrote. A file whose
# hash doesn't match was imported by hand or edited, and is left alone.
STORAGE_KEY: Final = f"{DOMAIN}.blueprints"
STORAGE_VERSION: Final = 1


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


async def async_render_blueprint(hass: HomeAssistant) -> Blueprint:
    """Return the blueprint as the integration installs and serves it."""
    bundled = await hass.async_add_executor_job(
        yaml_util.load_yaml_dict, BLUEPRINT_FILE
    )
    metadata = bundled["blueprint"]
    version = str((await async_get_integration(hass, DOMAIN)).version)
    if version != DEVELOPMENT_VERSION:
        metadata["description"] = metadata["description"].replace(
            VERSION_LINE, f"Version: {version}"
        )
    try:
        base = get_url(hass, allow_external=False, allow_cloud=False)
    except NoURLAvailableError:
        # Keep the GitHub URL from the file.
        _LOGGER.debug("No internal URL; the blueprint keeps its GitHub URL")
    else:
        metadata["source_url"] = f"{base}{BLUEPRINT_URL}"
    return Blueprint(
        bundled,
        path=BLUEPRINT_PATH,
        expected_domain="automation",
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
    )


class CyberqBlueprintView(HomeAssistantView):
    """
    Serve the alert blueprint.

    Without authentication: it's the public blueprint, and Spook fetches
    a blueprint's source_url without credentials.
    """

    url = BLUEPRINT_URL
    name = f"api:{DOMAIN}:blueprint"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        """Return the blueprint as YAML."""
        blueprint = await async_render_blueprint(request.app[KEY_HASS])
        return web.Response(text=blueprint.yaml(), content_type="text/yaml")


@callback
def async_register_blueprint_view(hass: HomeAssistant) -> None:
    """Serve the alert blueprint at BLUEPRINT_URL."""
    hass.http.register_view(CyberqBlueprintView())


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

    def read() -> str | None:
        return target.read_text(encoding="utf-8") if target.exists() else None

    current = await hass.async_add_executor_job(read)
    blueprint = await async_render_blueprint(hass)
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
