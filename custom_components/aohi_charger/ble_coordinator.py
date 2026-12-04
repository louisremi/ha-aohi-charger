"""Coordinator for Bluetooth-only AOHI chargers (AOC-C025)."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import ble_protocol as proto
from .ble_client import AohiBleClient, AohiBleError
from .const import DOMAIN, UPDATE_INTERVAL_SECONDS

_LOGGER = logging.getLogger(__name__)

# The charger announces every change with a cmd 6, several times a second while
# a device is negotiating. The app answers each one; coalescing them keeps the
# readings live without flooding the link.
CHANGE_COOLDOWN = 0.5


class AohiBleCoordinator(DataUpdateCoordinator[dict[int, int]]):
    """Holds the merged status of one charger, keyed by protocol tag.

    The first status reply after connecting carries every field; later ones
    carry only what changed since, so replies are merged rather than replaced.
    """

    def __init__(self, hass: HomeAssistant, address: str, serial: str) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{serial}",
            update_interval=timedelta(seconds=UPDATE_INTERVAL_SECONDS),
            request_refresh_debouncer=Debouncer(
                hass, _LOGGER, cooldown=CHANGE_COOLDOWN, immediate=False
            ),
        )
        self.address = address
        self.serial = serial
        self.device_info: dict[str, Any] = {}
        self._status: dict[int, int] = {}
        # What Home Assistant last asked each port switch to be. The charger
        # cannot report it for an empty port; see AohiBlePortSwitch.is_on.
        self.commanded: dict[int, bool] = {}
        self.client = AohiBleClient(
            hass, address, self._handle_changed, self._handle_connection_change
        )

    @callback
    def _handle_changed(self) -> None:
        self.hass.async_create_task(self.async_request_refresh())

    @callback
    def _handle_connection_change(self) -> None:
        if not self.client.is_connected:
            # Reconnect promptly instead of waiting out the poll interval.
            self.hass.async_create_task(self.async_request_refresh())

    async def _async_update_data(self) -> dict[int, int]:
        try:
            if not self.device_info:
                info = await self.client.async_request(proto.CMD_DEVICE_INFO)
                self.device_info = proto.decode_device_info(info.payload)
            reply = await self.client.async_request(proto.CMD_STATUS)
        except AohiBleError as err:
            raise UpdateFailed(str(err)) from err
        self._status.update(proto.decode_status(reply.payload))
        return dict(self._status)

    async def async_set(self, tag: int, value: int) -> None:
        """Write one setting, then read the result back."""
        self.commanded[tag] = bool(value)
        try:
            await self.client.async_request(proto.CMD_SET, proto.set_payload(tag, value))
        except AohiBleError as err:
            raise HomeAssistantError(str(err)) from err
        await self.async_request_refresh()

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        await self.client.async_disconnect()
