"""A Bluetooth-only charger set up end to end, with the radio faked out."""
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aohi_charger import ble_protocol as proto
from custom_components.aohi_charger.const import (
    CONF_ADDRESS,
    CONF_MODE,
    CONF_SERIAL,
    DOMAIN,
    MODE_BLE,
)

from .test_ble_protocol import A_DELTA, DEVICE_INFO, FULL_STATUS

ADDRESS = "C7:09:33:73:22:92"
SERIAL = "C70933732292"


class FakeClient:
    """Stands in for AohiBleClient: answers from captured frames, records writes."""

    def __init__(self, *_args, **_kwargs) -> None:
        self.status_replies = [FULL_STATUS, A_DELTA]
        self.writes: list[tuple[int, bytes]] = []
        self.is_connected = True
        self.async_disconnect = AsyncMock()

    async def async_request(self, cmd: int, payload: bytes = b"") -> proto.Frame:
        self.writes.append((cmd, payload))
        if cmd == proto.CMD_DEVICE_INFO:
            return proto.parse_frame(DEVICE_INFO)
        if cmd == proto.CMD_STATUS:
            raw = self.status_replies.pop(0) if self.status_replies else A_DELTA
            return proto.parse_frame(raw)
        return proto.Frame(seq=0, cmd=cmd, payload=b"")


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=ADDRESS,
        data={CONF_MODE: MODE_BLE, CONF_ADDRESS: ADDRESS, CONF_SERIAL: SERIAL},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
async def setup(hass: HomeAssistant, entry: MockConfigEntry):
    with patch(
        "custom_components.aohi_charger.ble_coordinator.AohiBleClient", FakeClient
    ), patch(
        # The bluetooth stack itself is not under test.
        "homeassistant.components.bluetooth.async_setup", return_value=True
    ), patch(
        "homeassistant.components.bluetooth_adapters.async_setup", return_value=True
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield hass.data[DOMAIN][entry.entry_id]


async def test_entities(hass: HomeAssistant, entry, setup):
    registry = er.async_get(hass)
    unique_ids = {
        e.unique_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    ports = ("C1", "C2", "C3", "A")
    assert unique_ids == {
        *(f"{SERIAL}_port_{p}" for p in ports),
        *(f"{SERIAL}_port_{p}_power" for p in ports),
        *(f"{SERIAL}_port_{p}_voltage" for p in ports),
        *(f"{SERIAL}_port_{p}_current" for p in ports),
        f"{SERIAL}_total_power",
        f"{SERIAL}_temperature",
        f"{SERIAL}_mode",
    }
    # No whole-device power switch: the C025 has no power button.
    assert f"{SERIAL}_power" not in unique_ids

    assert hass.states.get("switch.aohi_aoc_c025_port_c1").state == "off"
    assert hass.states.get("switch.aohi_aoc_c025_port_a").state == "off"
    assert hass.states.get("sensor.aohi_aoc_c025_temperature").state == "25"
    assert hass.states.get("select.aohi_aoc_c025_charging_mode").state == "Smart"
    # Voltage and current exist but start disabled.
    assert hass.states.get("sensor.aohi_aoc_c025_port_c1_voltage") is None


async def test_partial_status_is_merged(hass: HomeAssistant, setup):
    # The next status reply carries only port A; everything else must stay.
    await setup.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("switch.aohi_aoc_c025_port_a").state == "on"
    assert hass.states.get("sensor.aohi_aoc_c025_port_a_power").state == "25.6"
    assert hass.states.get("sensor.aohi_aoc_c025_total_power").state == "25.6"
    assert hass.states.get("switch.aohi_aoc_c025_port_c1").state == "off"
    assert hass.states.get("sensor.aohi_aoc_c025_temperature").state == "25"


async def test_switch_writes_the_port_tag(hass: HomeAssistant, setup):
    client: FakeClient = setup.client
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.aohi_aoc_c025_port_c1"}, blocking=True
    )
    assert (proto.CMD_SET, proto.set_payload(0x07, 1)) in client.writes

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.aohi_aoc_c025_port_a"}, blocking=True
    )
    assert (proto.CMD_SET, proto.set_payload(0x19, 0)) in client.writes


async def test_mode_select_writes_the_mode_tag(hass: HomeAssistant, setup):
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.aohi_aoc_c025_charging_mode", "option": "Turbo"},
        blocking=True,
    )
    assert (proto.CMD_SET, proto.set_payload(proto.TAG_MODE, 1)) in setup.client.writes
    assert hass.states.get("select.aohi_aoc_c025_charging_mode").attributes["options"] == [
        "Turbo", "Smart", "Manual",
    ]


async def test_empty_port_keeps_the_commanded_state(hass: HomeAssistant, setup):
    # C2 is empty: the charger keeps reporting 0 after it is switched on.
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.aohi_aoc_c025_port_c2"}, blocking=True
    )
    assert hass.states.get("switch.aohi_aoc_c025_port_c2").state == "on"
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.aohi_aoc_c025_port_c2"}, blocking=True
    )
    assert hass.states.get("switch.aohi_aoc_c025_port_c2").state == "off"


async def test_unload_disconnects(hass: HomeAssistant, entry, setup):
    client = setup.client
    assert await hass.config_entries.async_unload(entry.entry_id)
    client.async_disconnect.assert_awaited()
