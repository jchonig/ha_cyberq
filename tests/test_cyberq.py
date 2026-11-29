"""Tests for the CyberQ device library."""

from __future__ import annotations

import copy
import datetime as dt

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.cyberq.cyberq import (
    CYBERQ_SENSORS,
    CyberqDevice,
    CyberqSensorBoolean,
    CyberqSensorList,
    CyberqSensorNumber,
    CyberqSensors,
    CyberqSensorString,
    CyberqSensorTemperature,
    CyberqSensorTemperatureDifference,
    CyberqSensorTimer,
    Page,
)

from .conftest import (
    CLOUD_MAC,
    CLOUD_SERIAL,
    HOST,
    WIFI_MAC,
    WIFI_SERIAL,
    FakeCyberq,
)


def test_boolean() -> None:
    """Booleans are read from 0 and 1."""
    sensor = CyberqSensorBoolean("KEY_BEEPS", page=Page.SYSTEM)
    assert sensor.accept("1").value is True
    assert sensor.accept("0").value is False
    assert sensor.export(1) == 1
    with pytest.raises(ValueError, match="Read only"):
        CyberqSensorBoolean("FAN_SHORTED", read_only=True).export(1)


def test_list() -> None:
    """Lists are read as an index and written as one."""
    sensor = CyberqSensorList("DEG_UNITS", values=["Celsius", "Fahrenheit"])
    sensor.accept("1")
    assert sensor.index == 1
    assert sensor.value == "Fahrenheit"
    assert sensor.export("Celsius") == 0
    assert "Index: 1" in str(sensor)
    with pytest.raises(ValueError, match="Read only"):
        CyberqSensorList("X", values=["a"], read_only=True).export("a")


@pytest.mark.parametrize("value", ["2", "-1"])
def test_list_rejects_index_out_of_range(value: str) -> None:
    """An index outside the list is rejected and reported (#135)."""
    sensor = CyberqSensorList("DEG_UNITS", values=["Celsius", "Fahrenheit"])
    with pytest.raises(ValueError, match=f"DEG_UNITS: {value}$"):
        sensor.accept(value)


def test_number() -> None:
    """Numbers are integers within bounds."""
    sensor = CyberqSensorNumber("LCD_CONTRAST", min_value=0, max_value=100)
    assert sensor.accept("40").value == 40
    assert sensor.export(100) == 100
    for value in (-1, 101):
        with pytest.raises(ValueError, match="Invalid value"):
            sensor.export(value)
    with pytest.raises(ValueError, match="Read only"):
        CyberqSensorNumber("X", min_value=0, max_value=1, read_only=True).export(0)


def test_string() -> None:
    """Strings are passed through."""
    sensor = CyberqSensorString("COOK_NAME", page=Page.INDEX)
    assert sensor.accept("Brisket").value == "Brisket"
    assert sensor.export("Ribs") == "Ribs"
    assert str(sensor) == "Name: COOK_NAME Type: CyberqSensorString Value: Brisket"
    with pytest.raises(ValueError, match="Read only"):
        CyberqSensorString("X", read_only=True).export("a")


def test_timer() -> None:
    """Timers must look like HH:MM:SS."""
    sensor = CyberqSensorTimer("TIMER_CURR", read_only=True)
    assert sensor.accept("01:02:03").value == "01:02:03"
    assert sensor.seconds == 3723
    with pytest.raises(ValueError, match="Invalid timer"):
        sensor.accept("1:02:03")
    with pytest.raises(ValueError, match="Read only"):
        sensor.export("00:00:00")
    assert CyberqSensorTimer("X").export("00:01:00") == "00:01:00"


def test_temperature() -> None:
    """Temperatures are read in tenths and written in whole degrees."""
    sensor = CyberqSensorTemperature("COOK_SET", page=Page.INDEX)
    assert sensor.accept("2255").value == 225.5
    assert sensor.accept("OPEN").value == "OPEN"
    assert sensor.export(225.5) == 225
    for value in (31, 476):
        with pytest.raises(ValueError, match="Invalid value"):
            sensor.export(value)
    with pytest.raises(ValueError, match="Read only"):
        CyberqSensorTemperature("COOK_TEMP", read_only=True).export(100)


def test_temperature_difference() -> None:
    """Differences are read in tenths and bounded by their own limits."""
    sensor = CyberqSensorTemperatureDifference(
        "COOK_PROPBAND", min_value=5, max_value=100, page=Page.INDEX
    )
    assert sensor.accept("300").value == 30.0
    assert sensor.export(30) == 30
    for value in (4, 101):
        with pytest.raises(ValueError, match="Invalid value"):
            sensor.export(value)


def test_sensor_without_page() -> None:
    """Read-only sensors have no page to write to."""
    with pytest.raises(ValueError, match="Page not defined"):
        _ = CYBERQ_SENSORS["COOK_TEMP"].page
    assert CYBERQ_SENSORS["COOK_TEMP"].alias is None
    assert CYBERQ_SENSORS["COOK_PROPBAND"].alias == "PROPBAND"


def test_sensors_accept_alias() -> None:
    """Values are accepted by name or by the Cloud's alias."""
    sensors = CyberqSensors()
    sensors.accept("PROPBAND", "300")
    assert sensors.COOK_PROPBAND.value == 30.0
    with pytest.raises(AttributeError, match="Invalid key: BOGUS"):
        sensors.accept("BOGUS", "1")


def test_sensors_missing_key() -> None:
    """A value the device didn't report raises AttributeError (#136)."""
    sensors = CyberqSensors()
    assert not hasattr(sensors, "TIMER_CURR")
    with pytest.raises(AttributeError):
        _ = sensors.TIMER_CURR


def test_sensors_copy_and_compare() -> None:
    """A deep copy is equal but independent."""
    sensors = CyberqSensors()
    sensors.accept("COOK_SET", "2250")
    sensors.accept("COOK_NAME", "Pit")
    copied = copy.deepcopy(sensors)
    assert copied == sensors
    assert copied != "not sensors"
    copied.accept("COOK_SET", "2500")
    assert copied != sensors
    assert sensors.COOK_SET.value == 225.0
    assert "COOK_NAME=Name: COOK_NAME" in str(sensors)
    assert set(sensors.sensors) == {"COOK_SET", "COOK_NAME"}


def test_sensor_hash_and_compare() -> None:
    """Sensors with the same name and value are equal and hash alike."""
    first = CyberqSensorNumber("LCD_BACKLIGHT", min_value=0, max_value=100)
    second = CyberqSensorNumber("LCD_BACKLIGHT", min_value=0, max_value=100)
    first.accept("50")
    second.accept("50")
    assert first == second
    assert hash(first) == hash(second)
    assert first != "50"
    second.accept("60")
    assert first != second


def test_sensors_unhashable() -> None:
    """Sensors compare by value, so they aren't hashable."""
    with pytest.raises(TypeError):
        hash(CyberqSensors())


async def test_devices_have_own_sensors(hass: HomeAssistant) -> None:
    """Each device starts with its own, empty sensors."""
    session = async_get_clientsession(hass)
    first = CyberqDevice(HOST, session)
    second = CyberqDevice(HOST, session)
    first.sensors.accept("COOK_NAME", "Pit")
    assert not hasattr(second.sensors, "COOK_NAME")


async def test_url(hass: HomeAssistant) -> None:
    """The device URL has the port only when it isn't 80."""
    session = async_get_clientsession(hass)
    assert CyberqDevice(HOST, session).url == f"http://{HOST}/"
    assert CyberqDevice(HOST, session, port=8080).url == f"http://{HOST}:8080/"


async def test_wifi_update(hass: HomeAssistant, mock_cyberq_wifi: FakeCyberq) -> None:
    """A CyberQ WiFi is read from config.xml and status.xml."""
    cyberq = CyberqDevice(HOST, async_get_clientsession(hass))
    data = await cyberq.async_update()

    assert cyberq.cyberq_cloud is False
    assert cyberq.model == "CyberQ WiFi"
    assert cyberq.mac == WIFI_MAC
    assert cyberq.serial_number == WIFI_SERIAL
    assert cyberq.name == f"CyberQ {WIFI_SERIAL}"
    assert cyberq.sw_version == "1.7"
    # From wifi.htm, which splits the versions over two lines (#6).
    assert cyberq.hw_version == "2.49.12"
    assert str(cyberq) == f"Cyberq http://{HOST}:80: serial 3456 MAC: {WIFI_MAC}"
    assert cyberq.sensors is data

    assert data.COOK_NAME.value == "Smoked Brisket"
    assert data.COOK_SET.value == 33.0
    assert data.COOK_TEMP.value == 94.2
    assert data.COOK_STATUS.value == "high"
    assert data.FOOD1_NAME.value == "Brisket"
    assert data.FOOD1_SET.value == 52.0
    assert data.FOOD1_TEMP.value == 83.0
    assert data.FOOD1_STATUS.value == "done"
    assert data.FOOD2_TEMP.value == "OPEN"
    assert data.FOOD2_STATUS.value == "error"
    assert data.OUTPUT_PERCENT.value == 0
    assert data.TIMER_CURR.value == "00:00:00"
    assert data.DEG_UNITS.value == "Fahrenheit"
    assert data.COOKHOLD.value == 200.0
    assert data.TIMEOUT_ACTION.value == "No Action"
    assert data.OPENDETECT.value is True
    assert data.KEY_BEEPS.value is True
    assert data.MENU_SCROLLING.value is False
    assert data.LCD_BACKLIGHT.value == 50
    assert data.ALARM_BEEPS.value == "3"
    assert data.COOK_CYCTIME.value == 6
    # The WiFi doesn't report a shorted fan.
    assert not hasattr(data, "FAN_SHORTED")


async def test_wifi_propband_and_alarmdev_in_degrees(
    hass: HomeAssistant, mock_cyberq_wifi: FakeCyberq
) -> None:
    """The device reports 300 and 270 for 30.0 and 27.0 degrees F."""
    data = await CyberqDevice(HOST, async_get_clientsession(hass)).async_update()
    assert data.COOK_PROPBAND.value == 30.0
    assert data.ALARMDEV.value == 27.0


async def test_wifi_reads_config_on_every_update(
    hass: HomeAssistant, mock_cyberq_wifi: FakeCyberq
) -> None:
    """
    The WiFi re-reads config.xml on every update.

    Setpoints and names are only in config.xml, so this keeps changes
    made on the device's keypad current.
    """
    cyberq = CyberqDevice(HOST, async_get_clientsession(hass))
    await cyberq.async_update()
    mock_cyberq_wifi.set_value("COOK_SET", 250)
    data = await cyberq.async_update()

    assert mock_cyberq_wifi.gets("config.xml") == 2
    assert data.COOK_SET.value == 250.0
    # The versions are only read once.
    assert mock_cyberq_wifi.gets("wifi.htm") == 1


async def test_wifi_set(hass: HomeAssistant, mock_cyberq_wifi: FakeCyberq) -> None:
    """Values are posted to their page by name, then config.xml is re-read."""
    cyberq = CyberqDevice(HOST, async_get_clientsession(hass))
    await cyberq.async_update()
    reads = mock_cyberq_wifi.gets("config.xml")

    assert await cyberq.async_set("COOK_SET", 250) is True

    assert mock_cyberq_wifi.posts == [("index.htm", {"COOK_SET": 250})]
    assert mock_cyberq_wifi.gets("config.xml") == reads + 1
    assert cyberq.sensors.COOK_SET.value == 250.0


async def test_wifi_set_many_groups_by_page(
    hass: HomeAssistant, mock_cyberq_wifi: FakeCyberq
) -> None:
    """Values on the same page are sent in one POST."""
    cyberq = CyberqDevice(HOST, async_get_clientsession(hass))
    await cyberq.async_update()

    await cyberq.async_set_many(
        {"COOK_NAME": "Ribs", "FOOD1_NAME": "Rack", "COOK_RAMP": "Food 1"}
    )

    assert mock_cyberq_wifi.posts == [
        ("index.htm", {"COOK_NAME": "Ribs", "FOOD1_NAME": "Rack"}),
        ("control.htm", {"COOK_RAMP": 1}),
    ]


async def test_set_leaves_previous_data_unchanged(
    hass: HomeAssistant, mock_cyberq_wifi: FakeCyberq
) -> None:
    """
    A set writes into a copy of the data (#133).

    Otherwise the coordinator's data changes in place, the next refresh
    compares equal and entities keep showing the old value.
    """
    cyberq = CyberqDevice(HOST, async_get_clientsession(hass))
    before = await cyberq.async_update()

    await cyberq.async_set("COOK_SET", 250)

    assert before.COOK_SET.value == 33.0
    assert cyberq.sensors.COOK_SET.value == 250.0
    assert cyberq.sensors != before


async def test_set_rejects_read_only(
    hass: HomeAssistant, mock_cyberq_wifi: FakeCyberq
) -> None:
    """Read-only values are not posted."""
    cyberq = CyberqDevice(HOST, async_get_clientsession(hass))
    await cyberq.async_update()

    with pytest.raises(ValueError, match="Read only"):
        await cyberq.async_set("COOK_TEMP", 100)
    assert mock_cyberq_wifi.posts == []


async def test_cloud_update(hass: HomeAssistant, mock_cyberq_cloud: FakeCyberq) -> None:
    """A CyberQ Cloud is read from its HTML pages and status.xml."""
    cyberq = CyberqDevice(HOST, async_get_clientsession(hass))
    data = await cyberq.async_update()

    assert cyberq.cyberq_cloud is True
    assert cyberq.model == "CyberQ Cloud"
    assert cyberq.mac == CLOUD_MAC
    assert cyberq.serial_number == CLOUD_SERIAL
    assert cyberq.sw_version == "4.08"
    assert cyberq.hw_version == "2.49.12"

    assert data.COOK_NAME.value == "Thanksgiving"
    assert data.COOK_SET.value == 300.0
    assert data.COOK_TEMP.value == 73.2
    assert data.COOK_STATUS.value == "ok"
    assert data.FOOD1_NAME.value == "Breast"
    assert data.FOOD1_SET.value == 160.0
    assert data.FOOD3_SET.value == 32.0
    assert data.OUTPUT_PERCENT.value == 100
    assert data.FAN_SHORTED.value is False
    assert data.COOKHOLD.value == 200.0
    assert data.COOK_CYCTIME.value == 6
    assert data.COOK_PROPBAND.value == 30.0
    assert data.TIMEOUT_ACTION.value == "No Action"
    assert data.COOK_RAMP.value == "None"
    assert data.OPENDETECT.value is True
    assert data.LCD_BACKLIGHT.value == 100
    assert data.LCD_CONTRAST.value == 10
    assert data.DEG_UNITS.value == "Fahrenheit"
    assert data.ALARM_BEEPS.value == "5"
    assert data.MENU_SCROLLING.value is False


async def test_cloud_reads_pages_every_10_minutes(
    hass: HomeAssistant,
    mock_cyberq_cloud: FakeCyberq,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The Cloud's HTML pages are re-read every 10 minutes, status.xml always."""
    cyberq = CyberqDevice(HOST, async_get_clientsession(hass))
    await cyberq.async_update()
    freezer.tick(dt.timedelta(minutes=9))
    await cyberq.async_update()
    assert mock_cyberq_cloud.gets("control.htm") == 1
    assert mock_cyberq_cloud.gets("status.xml") == 2

    freezer.tick(dt.timedelta(minutes=2))
    await cyberq.async_update()
    assert mock_cyberq_cloud.gets("control.htm") == 2
    # The MAC and versions are only read once.
    assert mock_cyberq_cloud.gets("wifi.htm") == 1


@pytest.mark.parametrize(
    ("key", "value", "page", "field", "expected"),
    [
        ("COOK_SET", 250, "index.htm", "COOK_SET", 250.0),
        ("COOK_NAME", "Ribs", "index.htm", "COOK_NAME", "Ribs"),
        ("COOK_PROPBAND", 25, "control.htm", "PROPBAND", 25.0),
        ("ALARMDEV", 20, "control.htm", "ALARMDEV", 20.0),
        ("KEY_BEEPS", 1, "system.htm", "KEY_BEEPS", True),
        ("COOK_CYCTIME", 8, "control.htm", "CYCTIME", 8),
        ("LCD_CONTRAST", 20, "system.htm", "LCD_CONTRAST", 20),
    ],
)
async def test_cloud_set(
    hass: HomeAssistant,
    mock_cyberq_cloud: FakeCyberq,
    key: str,
    value: object,
    page: str,
    field: str,
    expected: object,
) -> None:
    """The Cloud's reply to a POST is the updated page, which is parsed."""
    cyberq = CyberqDevice(HOST, async_get_clientsession(hass))
    await cyberq.async_update()
    reads = mock_cyberq_cloud.gets(page)

    await cyberq.async_set(key, value)

    assert mock_cyberq_cloud.posts == [(page, {field: value})]
    assert mock_cyberq_cloud.ignored == []
    assert mock_cyberq_cloud.gets(page) == reads
    assert getattr(cyberq.sensors, key).value == expected


async def test_cloud_reads_every_form_value(
    hass: HomeAssistant, mock_cyberq_cloud: FakeCyberq
) -> None:
    """
    Values the Cloud only reports in its forms are read.

    system.htm ends with "KEY_BEEPS.selectedIndex = 0;} " and control.htm
    has "_ALARMDEV.value = TempPICToHTML(500,1);".
    """
    data = await CyberqDevice(HOST, async_get_clientsession(hass)).async_update()
    assert data.KEY_BEEPS.value is False
    assert data.ALARMDEV.value == 50.0
