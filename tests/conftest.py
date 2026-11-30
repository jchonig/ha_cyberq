"""Fixtures for the CyberQ tests."""

from __future__ import annotations

import re
from collections.abc import Generator
from http import HTTPStatus
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import PropertyMock, patch

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.syrupy import (
    HomeAssistantSnapshotExtension,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from syrupy.assertion import SnapshotAssertion
from yarl import URL

from custom_components.cyberq.const import DOMAIN, UPDATE_INTERVAL

FIXTURES = Path(__file__).parent / "fixtures"

HOST = "192.0.2.50"
PORT = 80
BASE_URL = f"http://{HOST}"

# The captures' MACs are replaced with these; the serial number is the
# last two bytes.
WIFI_MAC = "00:1E:C0:12:34:56"
WIFI_SERIAL = "3456"
CLOUD_MAC = "00:1E:C0:AB:CD:EF"
CLOUD_SERIAL = "CDEF"
DEVICE_NAME = f"CyberQ {WIFI_SERIAL}"

# The pages each model's integration code reads. The Cloud has no
# config.xml (it answers 404), which is how the integration tells them
# apart.
PAGES = {
    "wifi": ("config.xml", "status.xml", "wifi.htm"),
    "cloud": ("status.xml", "wifi.htm", "index.htm", "control.htm", "system.htm"),
}
FORM_PAGES = ("index.htm", "control.htm", "system.htm")


def load_page(model: str, name: str) -> str:
    """
    Return a captured device page.

    Read as bytes so the CRLF line endings the parsers split on survive.
    """
    return (FIXTURES / model / name).read_bytes().decode()


def form_fields(page: str) -> frozenset[str]:
    """
    Return the fields a page's form posts.

    Both models' forms have the same fields; the device ignores others.
    """
    text = load_page("wifi", page)
    return frozenset(
        re.findall(r'<(?:input|select)[^>]*\bname="?([A-Z0-9][A-Z0-9_]*)', text)
    )


def entity_id(hass: HomeAssistant, domain: str, key: str) -> str:
    """Return the entity ID of the entity with unique ID suffix key."""
    found = er.async_get(hass).async_get_entity_id(
        domain, DOMAIN, f"{DEVICE_NAME}_{key}"
    )
    assert found is not None, f"No {domain} entity {key}"
    return found


async def async_poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the coordinator poll the device once."""
    freezer.tick(UPDATE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


class FakeCyberq:
    """
    Serve a model's capture and apply POSTs to it as the device does.

    A POST only changes the fields its page's form has. The device takes
    temperatures in degrees F and reports them in tenths.
    """

    _TENTHS = re.compile(r"(_SET|_TEMP|COOKHOLD|ALARMDEV|PROPBAND)$")
    # status.xml and the forms name some values differently.
    _SAME: ClassVar[dict[str, str]] = {
        "COOK_PROPBAND": "PROPBAND",
        "PROPBAND": "COOK_PROPBAND",
        "COOK_CYCTIME": "CYCTIME",
        "CYCTIME": "COOK_CYCTIME",
    }

    def __init__(self, aioclient_mock: AiohttpClientMocker, model: str) -> None:
        """Register the device's pages."""
        self.mock = aioclient_mock
        self.model = model
        self.pages = {page: load_page(model, page) for page in PAGES[model]}
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.ignored: list[tuple[str, str]] = []
        self.error: Exception | None = None
        if model == "cloud":
            aioclient_mock.get(f"{BASE_URL}/config.xml", status=HTTPStatus.NOT_FOUND)
        for page in self.pages:
            aioclient_mock.get(f"{BASE_URL}/{page}", side_effect=self._get)
        for page in FORM_PAGES:
            aioclient_mock.post(f"{BASE_URL}/{page}", side_effect=self._post)
        aioclient_mock.post(f"{BASE_URL}/booting.htm", side_effect=self._reboot)

    def gets(self, page: str) -> int:
        """Return how many times a page was read."""
        return sum(
            1
            for method, url, _data, _headers in self.mock.mock_calls
            if method.upper() == "GET" and url.path == f"/{page}"
        )

    def set_value(self, key: str, value: Any) -> None:
        """Set a value as if it were changed on the device, in degrees F."""
        if self._TENTHS.search(key):
            value = round(float(value) * 10)
        elif isinstance(value, float) and value.is_integer():
            # Number entities post floats; both models store 8 for 8.0.
            value = int(value)
        for name in {key, self._SAME.get(key, key)}:
            self.set_raw(name, str(value))

    def set_raw(self, key: str, value: str) -> None:
        """Set a value exactly as the device reports it, in every page."""
        form = rf"document\.mainForm\.{key}\.(?:value|selectedIndex) = "
        for page, text in self.pages.items():
            # XML: <KEY>value</KEY>
            updated = re.sub(rf"<{key}>[^<]*</{key}>", f"<{key}>{value}</{key}>", text)
            # The Cloud's forms: _KEY.value = TempPICToHTML(tenths,0);
            updated = re.sub(
                rf"(document\.mainForm\._{key}\.value = TempPICToHTML\()\d+",
                rf"\g<1>{value}",
                updated,
            )
            # KEY.value = "text"; or KEY.selectedIndex = 1;
            updated = re.sub(
                rf'({form})("?)[^;"]*"?;',
                lambda m: f"{m.group(1)}{m.group(2)}{value}{m.group(2)};",
                updated,
            )
            self.pages[page] = updated

    def _response(self, method: str, url: URL, text: str) -> AiohttpClientMockResponse:
        return AiohttpClientMockResponse(method, url, text=text, exc=self.error)

    async def _get(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        return self._response(method, url, self.pages[url.path.lstrip("/")])

    async def _reboot(
        self, method: str, url: URL, data: dict[str, Any]
    ) -> AiohttpClientMockResponse:
        # The device replies, then stops answering while it reboots.
        self.posts.append(("booting.htm", dict(data)))
        return self._response(method, url, load_page(self.model, "booting.htm"))

    async def _post(
        self, method: str, url: URL, data: dict[str, Any]
    ) -> AiohttpClientMockResponse:
        page = url.path.lstrip("/")
        self.posts.append((page, dict(data)))
        if self.error is None:
            for key, value in data.items():
                if key in form_fields(page):
                    self.set_value(key, value)
                else:
                    self.ignored.append((page, key))
        # The Cloud replies with the updated page, which the integration
        # parses; the WiFi's reply is ignored and config.xml re-read.
        reply = self.pages[page] if self.model == "cloud" else ""
        return self._response(method, url, reply)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,
) -> None:
    """Load the integration from custom_components."""


@pytest.fixture
def snapshot(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """
    Serialize Home Assistant objects without IDs and timestamps.

    syrupy's own fixture otherwise shadows the plugin's.
    """
    return snapshot.use_extension(HomeAssistantSnapshotExtension)


@pytest.fixture(autouse=True)
def mock_http_server_start() -> Generator[None]:
    """
    Don't open a listening socket for the http dependency.

    hass_client serves the app without one.
    """
    with patch("homeassistant.components.http.start_http_server_and_save_config"):
        yield


@pytest.fixture
def entity_registry_enabled_by_default() -> Generator[None]:
    """Enable the entities that are disabled by default."""
    with patch(
        "homeassistant.helpers.entity.Entity.entity_registry_enabled_default",
        new_callable=PropertyMock,
        return_value=True,
    ):
        yield


@pytest.fixture
def us_customary_units(hass: HomeAssistant) -> None:
    """Use degrees F, the device's unit, so values aren't converted."""
    hass.config.units = US_CUSTOMARY_SYSTEM


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a config entry for the WiFi capture."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=HOST,
        data={CONF_HOST: HOST, CONF_PORT: PORT},
        unique_id=WIFI_SERIAL,
    )


@pytest.fixture
def mock_cyberq_wifi(aioclient_mock: AiohttpClientMocker) -> FakeCyberq:
    """Serve the pages of a CyberQ WiFi."""
    return FakeCyberq(aioclient_mock, "wifi")


@pytest.fixture
def mock_cyberq_cloud(aioclient_mock: AiohttpClientMocker) -> FakeCyberq:
    """Serve the pages of a CyberQ Cloud."""
    return FakeCyberq(aioclient_mock, "cloud")


@pytest.fixture
def cloud_config_entry() -> MockConfigEntry:
    """Return a config entry for the Cloud capture."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=HOST,
        data={CONF_HOST: HOST, CONF_PORT: PORT},
        unique_id=CLOUD_SERIAL,
    )


@pytest.fixture
def platforms() -> list[Platform] | None:
    """Return the platforms to set up, or None for all of them."""
    return None


async def async_setup_integration(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    platforms: list[Platform] | None = None,
) -> None:
    """Set up the integration, with all platforms or only some."""
    entry.add_to_hass(hass)
    if platforms is None:
        assert await hass.config_entries.async_setup(entry.entry_id)
    else:
        with patch("custom_components.cyberq.PLATFORMS", platforms):
            assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


@pytest.fixture
async def init_integration(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_cyberq_wifi: FakeCyberq,
    platforms: list[Platform] | None,
) -> MockConfigEntry:
    """Set up the integration with the WiFi capture."""
    await async_setup_integration(hass, mock_config_entry, platforms)
    return mock_config_entry
