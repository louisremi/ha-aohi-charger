"""Bluetooth discovery and manual pick of a Bluetooth-only charger."""
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.bluetooth import BluetoothServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aohi_charger.config_flow import parse_ble_name
from custom_components.aohi_charger.const import (
    CONF_ADDRESS,
    CONF_MODE,
    CONF_SERIAL,
    DOMAIN,
    MODE_BLE,
)

ADDRESS = "C7:09:33:73:22:92"
INFO = BluetoothServiceInfo(
    name="AOC-C025_C70933732292",
    address=ADDRESS,
    rssi=-60,
    manufacturer_data={},
    service_data={},
    service_uuids=["0000ffff-0000-1000-8000-00805f9b34fb"],
    source="local",
)


@pytest.fixture(autouse=True)
def no_setup(enable_bluetooth):
    """Mocked Bluetooth stack, so no flow touches a real adapter or D-Bus.

    Without it the bluetooth dependency tries to open a socket, which
    pytest-socket blocks on CI runners (it passes only where there is no
    D-Bus at all).
    """
    with patch("custom_components.aohi_charger.async_setup_entry", return_value=True):
        yield


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("AOC-C025_C70933732292", ("AOC-C025", "C70933732292")),
        ("AOC-C022-9a", None),
        ("AOC-C025_", None),
        (None, None),
        ("Salon", None),
    ],
)
def test_parse_ble_name(name, expected):
    assert parse_ble_name(name) == expected


async def test_discovery_creates_entry(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data=INFO
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "bluetooth_confirm"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "AOHI AOC-C025 (C70933732292)"
    assert result["data"] == {
        CONF_MODE: MODE_BLE, CONF_ADDRESS: ADDRESS, CONF_SERIAL: "C70933732292",
    }
    assert result["result"].unique_id == ADDRESS


async def test_discovery_of_configured_charger_aborts(hass: HomeAssistant):
    MockConfigEntry(domain=DOMAIN, unique_id=ADDRESS).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_BLUETOOTH}, data=INFO
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_pick_from_discovered(hass: HomeAssistant):
    with patch(
        "custom_components.aohi_charger.config_flow.async_discovered_service_info",
        return_value=[INFO],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "bluetooth_pick"}
        )
        assert result["step_id"] == "bluetooth_pick"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_SERIAL] == "C70933732292"


async def test_pick_with_nothing_in_range_aborts(hass: HomeAssistant):
    with patch(
        "custom_components.aohi_charger.config_flow.async_discovered_service_info",
        return_value=[],
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"next_step_id": "bluetooth_pick"}
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_ble_devices"
