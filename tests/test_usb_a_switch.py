"""The C022's USB-A pair: one switch for both ports, a power sensor each."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aohi_charger.api import AohiApiClient
from custom_components.aohi_charger.const import CONF_COUNTRY, DOMAIN

SN = "5A00AC03M01260114123051361000721"


def status(a1: bool, a2: bool) -> dict:
    return {
        "poweron": True,
        "mode": 2,
        "allPower": 4,
        "batTemp": 27,
        "cPorts": [{"name": f"C{i}", "poweron": True, "power": 0} for i in range(1, 5)],
        "aPorts": [
            {"name": "A1", "poweron": a1, "power": 250, "voltage": 500, "current": 50},
            {"name": "A2", "poweron": a2, "power": 200, "voltage": 500, "current": 40},
        ],
    }


@pytest.fixture
def client():
    client = MagicMock(spec=AohiApiClient)
    client.is_local = False
    client.async_login = AsyncMock()
    client.async_get_devices = AsyncMock(
        return_value=[{"sn": SN, "name": "Chargeur bureau", "model": "AOC-C022"}]
    )
    client.async_connect_mqtt = AsyncMock()
    client.async_subscribe_devices = AsyncMock()
    client.async_get_status = AsyncMock(return_value=status(True, True))
    client.async_get_device_info = AsyncMock(return_value={})
    client.async_set_ports_power = AsyncMock()
    client.async_disconnect = AsyncMock()
    return client


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="1",
        data={"email": "e", "password": "p", CONF_COUNTRY: "France"},
    )
    entry.add_to_hass(hass)
    return entry


async def _setup(hass, entry, client):
    with patch("custom_components.aohi_charger.AohiApiClient", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


async def test_one_switch_and_two_sensors(hass: HomeAssistant, entry, client):
    await _setup(hass, entry, client)
    registry = er.async_get(hass)
    unique_ids = {
        e.unique_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert f"{SN}_port_A" in unique_ids
    assert f"{SN}_port_A1" not in unique_ids
    assert f"{SN}_port_A2" not in unique_ids
    # Power is still reported per port.
    assert {f"{SN}_port_A1_power", f"{SN}_port_A2_power"} <= unique_ids
    assert hass.states.get("switch.chargeur_bureau_usb_a_ports").state == "on"
    assert hass.states.get("sensor.chargeur_bureau_port_a1_power").state == "2.5"
    assert hass.states.get("sensor.chargeur_bureau_port_a2_power").state == "2.0"


async def test_switch_sends_both_ports_at_once(hass: HomeAssistant, entry, client):
    await _setup(hass, entry, client)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.chargeur_bureau_usb_a_ports"},
        blocking=True,
    )
    client.async_set_ports_power.assert_awaited_once_with(SN, ("A1", "A2"), False)


@pytest.mark.parametrize(
    ("a1", "a2", "expected"),
    [(True, True, "on"), (False, False, "off"), (True, False, "on")],
)
async def test_state(hass: HomeAssistant, entry, client, a1, a2, expected):
    client.async_get_status.return_value = status(a1, a2)
    await _setup(hass, entry, client)
    assert hass.states.get("switch.chargeur_bureau_usb_a_ports").state == expected


async def test_old_per_port_switches_are_removed(hass: HomeAssistant, entry, client):
    registry = er.async_get(hass)
    for port in ("A1", "A2"):
        registry.async_get_or_create(
            "switch", DOMAIN, f"{SN}_port_{port}", config_entry=entry
        )
    kept = registry.async_get_or_create(
        "sensor", DOMAIN, f"{SN}_port_A1_power", config_entry=entry
    )
    await _setup(hass, entry, client)
    assert registry.async_get_entity_id("switch", DOMAIN, f"{SN}_port_A1") is None
    assert registry.async_get_entity_id("switch", DOMAIN, f"{SN}_port_A2") is None
    assert registry.async_get(kept.entity_id) is not None


async def test_payload_carries_both_ports(hass: HomeAssistant):
    client = AohiApiClient(hass, "e", "p", "France")
    client._latest_status[SN] = status(True, True)
    with patch.object(client, "_async_request", AsyncMock()) as request:
        await client.async_set_ports_power(SN, ("A1", "A2"), False)
    extra = request.await_args.kwargs["extra"]
    assert [p["name"] for p in extra["state"]["aPorts"]] == ["A1", "A2"]
    assert all(p["poweron"] is False for p in extra["state"]["aPorts"])
