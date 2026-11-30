"""Tests for installing the alert blueprint."""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.components.automation.helpers import async_get_blueprints
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.core_config import async_process_ha_core_config
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.cyberq.alert_blueprint import (
    BLUEPRINT_FILE,
    BLUEPRINT_PATH,
    BLUEPRINT_URL,
    STORAGE_KEY,
    STORAGE_VERSION,
    async_install_blueprint,
    async_register_blueprint_view,
)

from .conftest import FakeCyberq, async_setup_integration

OLD_BLUEPRINT = """\
blueprint:
  name: CyberQ Alerts
  domain: automation
trigger: []
action: []
"""


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture
def config_dir(hass: HomeAssistant, tmp_path: Path) -> Path:
    """Use an empty configuration directory."""
    hass.config.config_dir = str(tmp_path)
    return tmp_path


@pytest.fixture
def target(config_dir: Path) -> Path:
    """Return where the blueprint is installed."""
    return config_dir / "blueprints" / "automation" / BLUEPRINT_PATH


@pytest.fixture
async def reloads(hass: HomeAssistant, config_dir: Path) -> list[ServiceCall]:
    """Set up automations, recording reloads instead of reading YAML."""
    assert await async_setup_component(hass, "automation", {})
    return async_mock_service(hass, "automation", "reload")


def _written(hass_storage: dict[str, Any]) -> dict[str, str]:
    return hass_storage[STORAGE_KEY]["data"]


def _record(hass_storage: dict[str, Any], text: str) -> None:
    """Record text as the blueprint the integration last wrote."""
    hass_storage[STORAGE_KEY] = {
        "version": STORAGE_VERSION,
        "key": STORAGE_KEY,
        "data": {BLUEPRINT_PATH: _sha256(text)},
    }


async def test_installs_missing_blueprint(
    hass: HomeAssistant,
    reloads: list[ServiceCall],
    target: Path,
    hass_storage: dict[str, Any],
) -> None:
    """A missing blueprint is installed, valid, and recorded."""
    await async_install_blueprint(hass)

    text = target.read_text(encoding="utf-8")
    assert _written(hass_storage) == {BLUEPRINT_PATH: _sha256(text)}
    blueprint = await async_get_blueprints(hass).async_get_blueprint(BLUEPRINT_PATH)
    assert blueprint.name == "CyberQ Alerts"
    assert set(blueprint.inputs) == {
        "cyberq_entities",
        "notify_device",
        "cyberq_states",
        "cyberq_channel",
    }
    assert reloads == []
    assert "Version: development" in blueprint.metadata["description"]
    assert (
        "brands.home-assistant.io/cyberq/icon.png" in blueprint.metadata["description"]
    )


def _integration_version(version: str) -> Any:
    """Patch the integration's version, as a release build sets it."""

    async def get(hass: HomeAssistant, domain: str) -> SimpleNamespace:
        return SimpleNamespace(version=version)

    return patch("custom_components.cyberq.alert_blueprint.async_get_integration", get)


async def test_release_version_and_url(
    hass: HomeAssistant,
    reloads: list[ServiceCall],
    target: Path,
) -> None:
    """A release fills in its version and this instance's URL; upgrades update it."""
    await async_process_ha_core_config(hass, {"internal_url": "http://ha.test:8123"})
    with _integration_version("0.5.1"):
        await async_install_blueprint(hass)
    text = target.read_text(encoding="utf-8")
    assert "Version: 0.5.1" in text
    assert "Version: development" not in text
    assert f"source_url: http://ha.test:8123{BLUEPRINT_URL}" in text

    with _integration_version("0.5.2"):
        await async_install_blueprint(hass)
    assert "Version: 0.5.2" in target.read_text(encoding="utf-8")
    assert len(reloads) == 1


async def test_served_blueprint_matches_installed(
    hass: HomeAssistant,
    reloads: list[ServiceCall],
    target: Path,
    hass_client_no_auth: ClientSessionGenerator,
) -> None:
    """The served blueprint, fetched without login, is the installed text."""
    await async_process_ha_core_config(hass, {"internal_url": "http://ha.test:8123"})
    assert await async_setup_component(hass, "http", {})
    async_register_blueprint_view(hass)
    await async_install_blueprint(hass)

    client = await hass_client_no_auth()
    response = await client.get(BLUEPRINT_URL)
    assert response.status == 200
    assert await response.text() == target.read_text(encoding="utf-8")


async def test_installed_on_setup(
    hass: HomeAssistant,
    reloads: list[ServiceCall],
    target: Path,
    mock_config_entry: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
) -> None:
    """Setting up the integration installs the blueprint."""
    await async_setup_integration(hass, mock_config_entry)
    assert target.exists()


async def test_current_blueprint_is_left_unchanged(
    hass: HomeAssistant,
    reloads: list[ServiceCall],
    target: Path,
) -> None:
    """An up-to-date blueprint isn't written again."""
    await async_install_blueprint(hass)
    mtime = target.stat().st_mtime_ns

    with patch(
        "homeassistant.components.blueprint.models.DomainBlueprints.async_add_blueprint"
    ) as add:
        await async_install_blueprint(hass)

    add.assert_not_called()
    assert target.stat().st_mtime_ns == mtime


async def test_updates_older_installed_blueprint(
    hass: HomeAssistant,
    reloads: list[ServiceCall],
    target: Path,
    hass_storage: dict[str, Any],
) -> None:
    """An older blueprint the integration wrote is replaced and reloaded."""
    target.parent.mkdir(parents=True)
    target.write_text(OLD_BLUEPRINT, encoding="utf-8")
    _record(hass_storage, OLD_BLUEPRINT)

    await async_install_blueprint(hass)

    text = target.read_text(encoding="utf-8")
    assert text != OLD_BLUEPRINT
    assert "Probe status sensors" in text
    assert _written(hass_storage) == {BLUEPRINT_PATH: _sha256(text)}
    assert len(reloads) == 1


@pytest.mark.parametrize("recorded", [None, "something else"])
async def test_leaves_unmanaged_blueprint(
    hass: HomeAssistant,
    reloads: list[ServiceCall],
    target: Path,
    hass_storage: dict[str, Any],
    recorded: str | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A blueprint imported by hand, or edited, isn't overwritten."""
    target.parent.mkdir(parents=True)
    target.write_text(OLD_BLUEPRINT, encoding="utf-8")
    if recorded is not None:
        _record(hass_storage, recorded)

    await async_install_blueprint(hass)

    assert target.read_text(encoding="utf-8") == OLD_BLUEPRINT
    assert "Not updating blueprint" in caplog.text
    assert reloads == []


async def test_skipped_without_automations(hass: HomeAssistant, target: Path) -> None:
    """Nothing is installed when automations aren't set up."""
    await async_install_blueprint(hass)
    assert not target.exists()


async def test_install_failure_is_logged(
    hass: HomeAssistant,
    reloads: list[ServiceCall],
    target: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failure to write the blueprint is logged, not raised."""
    with patch(
        "homeassistant.components.blueprint.models.DomainBlueprints.async_add_blueprint",
        side_effect=OSError("read-only"),
    ):
        await async_install_blueprint(hass)

    assert "Couldn't install the CyberQ Alerts blueprint: read-only" in caplog.text
    assert not target.exists()


def test_bundled_blueprint_source_url() -> None:
    """The blueprint's source URL is where it lives on main."""
    text = BLUEPRINT_FILE.read_text(encoding="utf-8")
    assert (
        "source_url: https://raw.githubusercontent.com/jchonig/ha_cyberq/refs/heads/"
        "main/custom_components/cyberq/blueprints/cyberq_alert.yaml" in text
    )
