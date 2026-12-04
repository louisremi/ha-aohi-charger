"""Bluetooth protocol of the AOHI AOC-C025 (240W Smart Charger).

The C025 has no WiFi at all: the AOHI app drives it over BLE only, so none of
the cloud/MQTT machinery in ``api.py`` applies. Everything here was worked out
from an Android HCI snoop log of the official app and then confirmed against
a real charger (firmware 0.1.2); see ``tools/PROTOCOL.md``.

Pure functions only -- no Home Assistant imports -- so it can be tested
against captured frames directly.

Frame layout, both directions::

    55 AA | 00 | seq | cmd | len (3 bytes, big-endian) | payload | checksum

``checksum = (sum(frame[2:8 + len]) - 1) & 0xFF``. Replies carry seq 0.

Payloads are a run of TLV entries: ``tag (1) | length (1) | value``, with
numeric values big-endian.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# GATT layout. Service 0xFFFF carries the app protocol; the charger also
# exposes a vendor service 0xFAF0 that the app never touches.
SERVICE_UUID = "0000ffff-0000-1000-8000-00805f9b34fb"
WRITE_CHAR_UUID = "07af27a5-9c22-11ea-9afe-02fcdc4e7412"
NOTIFY_CHAR_UUID = "00001234-0000-1000-8000-00805f9b34fb"

HEADER = b"\x55\xaa"

CMD_DEVICE_INFO = 1
CMD_STATUS = 4
CMD_SET = 5
# Sent by the charger, unprompted, whenever something changed. The app answers
# every one with a CMD_STATUS request; the reply then carries only the deltas.
CMD_CHANGED = 6

TAG_MODE = 0x01
TAG_TEMPERATURE = 0x02


@dataclass(frozen=True)
class PortTags:
    """Status/settings tags for one output port."""

    voltage: int   # millivolts
    current: int   # milliamps
    power: int     # tenths of a watt
    switch: int    # 1 = on, 0 = off; writable


# The C025's ports, in front-panel order. Verified on the device: C1 reported
# 19968 mV x 3602 mA alongside power 719, i.e. 71.9 W.
C025_PORTS: dict[str, PortTags] = {
    "C1": PortTags(0x03, 0x04, 0x05, 0x07),
    "C2": PortTags(0x08, 0x09, 0x0A, 0x0C),
    "C3": PortTags(0x0D, 0x0E, 0x0F, 0x11),
    "A": PortTags(0x15, 0x16, 0x17, 0x19),
}

# Device-info (cmd 1) tags. These values are text, not numbers.
INFO_TEXT_TAGS = {0x01: "vendor", 0x02: "model", 0x03: "version", 0x04: "serial"}


class FrameError(ValueError):
    """A notification that is not a well-formed frame."""


@dataclass(frozen=True)
class Frame:
    seq: int
    cmd: int
    payload: bytes


def checksum(body: bytes) -> int:
    """Checksum over everything between the 55 AA header and the checksum byte."""
    return (sum(body) - 1) & 0xFF


def build_frame(seq: int, cmd: int, payload: bytes = b"") -> bytes:
    body = bytes((0, seq & 0xFF, cmd)) + len(payload).to_bytes(3, "big") + payload
    return HEADER + body + bytes((checksum(body),))


def parse_frame(data: bytes) -> Frame:
    if len(data) < 9 or data[:2] != HEADER:
        raise FrameError(f"not an AOHI frame: {data.hex()}")
    length = int.from_bytes(data[5:8], "big")
    if len(data) < 9 + length:
        raise FrameError(f"truncated frame: {data.hex()}")
    body = data[2 : 8 + length]
    if checksum(body) != data[8 + length]:
        raise FrameError(f"bad checksum: {data.hex()}")
    return Frame(seq=data[3], cmd=data[4], payload=bytes(data[8 : 8 + length]))


def decode_tlv(payload: bytes) -> list[tuple[int, bytes]]:
    entries: list[tuple[int, bytes]] = []
    i = 0
    while i + 2 <= len(payload):
        tag, length = payload[i], payload[i + 1]
        value = payload[i + 2 : i + 2 + length]
        if len(value) != length:
            raise FrameError(f"truncated TLV entry 0x{tag:02x}")
        entries.append((tag, bytes(value)))
        i += 2 + length
    return entries


def encode_tlv(tag: int, value: int, size: int = 1) -> bytes:
    return bytes((tag, size)) + value.to_bytes(size, "big")


def set_payload(tag: int, value: int) -> bytes:
    """Payload of a cmd 5 write. The app always sends one-byte values."""
    return encode_tlv(tag, value, 1)


def decode_status(payload: bytes) -> dict[int, int]:
    """A cmd 4 reply, as {tag: integer value}. Partial replies give partial dicts."""
    return {tag: int.from_bytes(value, "big") for tag, value in decode_tlv(payload)}


def decode_device_info(payload: bytes) -> dict[str, Any]:
    """A cmd 1 reply: vendor, model, firmware version, serial and MAC."""
    info: dict[str, Any] = {}
    for tag, value in decode_tlv(payload):
        if tag in INFO_TEXT_TAGS:
            info[INFO_TEXT_TAGS[tag]] = value.decode("ascii", "replace")
        elif tag == 0x05 and len(value) == 6:
            info["mac"] = ":".join(f"{b:02X}" for b in value)
    return info


def port_values(status: dict[int, int], port: str) -> dict[str, float | bool | None]:
    """Readable values for one port out of a merged status dict."""
    tags = C025_PORTS[port]

    def scaled(tag: int, factor: float) -> float | None:
        raw = status.get(tag)
        return None if raw is None else raw / factor

    switch = status.get(tags.switch)
    return {
        "voltage": scaled(tags.voltage, 1000),
        "current": scaled(tags.current, 1000),
        "power": scaled(tags.power, 10),
        "on": None if switch is None else bool(switch),
    }


def total_power(status: dict[int, int]) -> float | None:
    """Sum of the per-port power readings, in watts."""
    values = [status.get(tags.power) for tags in C025_PORTS.values()]
    if all(v is None for v in values):
        return None
    return sum(v or 0 for v in values) / 10
