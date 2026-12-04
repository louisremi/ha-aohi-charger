"""The cloud entry must not take on Bluetooth-only chargers."""
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant

from custom_components.aohi_charger.api import AohiApiClient


async def test_bluetooth_only_models_are_skipped(hass: HomeAssistant):
    client = AohiApiClient(hass, "e", "p", "France")
    listing = {
        "code": 0,
        "data": [
            {
                "devices": [
                    {"sn": "5A00", "model": "AOC-C022"},
                    {"sn": "C70933732292", "model": "AOC-C025"},
                ]
            }
        ],
    }
    with patch.object(client, "_async_get_authed", AsyncMock(return_value=listing)):
        devices = await client.async_get_devices()
    assert [d["sn"] for d in devices] == ["5A00"]
