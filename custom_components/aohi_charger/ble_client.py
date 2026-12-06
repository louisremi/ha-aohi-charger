"""BLE transport for Bluetooth-only AOHI chargers (AOC-C025).

Holds one connection to the charger, sends one request at a time and matches
each reply on its command number -- replies always carry sequence number 0, so
the command is all there is to match on. Connections go through Home
Assistant's Bluetooth stack, so a local adapter and an ESPHome Bluetooth proxy
work alike.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from bleak.exc import BleakError
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    BleakConnectionError,
    BleakNotFoundError,
    establish_connection,
)
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback

from . import ble_protocol as proto

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = 5


class AohiBleError(Exception):
    """The charger could not be reached or did not answer."""


class AohiBleClient:
    """One charger, one connection."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        on_changed: Callable[[], None],
        on_connection_change: Callable[[], None],
    ) -> None:
        self._hass = hass
        self._address = address
        self._on_changed = on_changed
        self._on_connection_change = on_connection_change
        self._client: BleakClientWithServiceCache | None = None
        self._connect_lock = asyncio.Lock()
        self._request_lock = asyncio.Lock()
        self._pending: tuple[int, asyncio.Future[proto.Frame]] | None = None
        self._seq = 0

    @property
    def is_connected(self) -> bool:
        return self._client is not None and self._client.is_connected

    async def _async_ensure_connected(self) -> BleakClientWithServiceCache:
        async with self._connect_lock:
            if self._client is not None and self._client.is_connected:
                return self._client

            device = bluetooth.async_ble_device_from_address(
                self._hass, self._address, connectable=True
            )
            if device is None:
                raise AohiBleError(
                    f"{self._address} is not in range of any Bluetooth adapter or proxy"
                )
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    device,
                    self._address,
                    disconnected_callback=self._handle_disconnect,
                    ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                        self._hass, self._address, connectable=True
                    )
                    or device,
                )
                await client.start_notify(proto.NOTIFY_CHAR_UUID, self._handle_notify)
            except (BleakError, BleakConnectionError, BleakNotFoundError, TimeoutError) as err:
                raise AohiBleError(f"could not connect to {self._address}: {err}") from err

            _LOGGER.debug("Connected to %s", self._address)
            self._client = client
            self._on_connection_change()
            return client

    @callback
    def _handle_disconnect(self, client: BleakClientWithServiceCache) -> None:
        if client is not self._client:
            return
        _LOGGER.debug("Disconnected from %s", self._address)
        self._client = None
        if self._pending and not self._pending[1].done():
            self._pending[1].set_exception(AohiBleError("disconnected"))
        self._on_connection_change()

    @callback
    def _handle_notify(self, _sender: object, data: bytearray) -> None:
        try:
            frame = proto.parse_frame(bytes(data))
        except proto.FrameError as err:
            _LOGGER.debug("Ignoring notification from %s: %s", self._address, err)
            return

        if frame.cmd == proto.CMD_CHANGED:
            self._on_changed()
            return

        if self._pending and self._pending[0] == frame.cmd:
            fut = self._pending[1]
            if not fut.done():
                fut.set_result(frame)

    async def async_request(self, cmd: int, payload: bytes = b"") -> proto.Frame:
        """Send one command and wait for its reply."""
        async with self._request_lock:
            client = await self._async_ensure_connected()
            fut: asyncio.Future[proto.Frame] = self._hass.loop.create_future()
            self._pending = (cmd, fut)
            self._seq = (self._seq + 1) & 0xFF
            try:
                await client.write_gatt_char(
                    proto.WRITE_CHAR_UUID,
                    proto.build_frame(self._seq, cmd, payload),
                    response=False,
                )
                async with asyncio.timeout(REQUEST_TIMEOUT):
                    return await fut
            except TimeoutError as err:
                raise AohiBleError(
                    f"no reply from {self._address} to command {cmd}"
                ) from err
            except BleakError as err:
                raise AohiBleError(f"write to {self._address} failed: {err}") from err
            finally:
                self._pending = None

    async def async_disconnect(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            try:
                await client.disconnect()
            except BleakError:
                _LOGGER.debug("Error disconnecting from %s", self._address, exc_info=True)
