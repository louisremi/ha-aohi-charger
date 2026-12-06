"""The AOC-C025 BLE protocol, checked against frames captured from a real charger."""
import pytest

from custom_components.aohi_charger import ble_protocol as proto

# Notifications captured from an AOC-C025 (firmware 0.1.2) talking to the app.
DEVICE_INFO = bytes.fromhex(
    "55aa0000010000310108494e4a4f494e49430208414f432d433032350305302e312e32"
    "040c4337303933333733323239320506c709337322922f"
)
FULL_STATUS = bytes.fromhex(
    "55aa00000400005a0101020201190304000000000404000000000504000000000701000804"
    "000000000904000000000a04000000000c01001504000000001604000000001704000000"
    "001901000d04000000000e04000000000f040000000011010081"
)
C1_DELTA = bytes.fromhex(
    "55aa000004000015030400004e10040400000014050400000003070101ae"
)
A_DELTA = bytes.fromhex(
    "55aa000004000015150400002f6416040000084617040000010019010163"
)
SET_ACK = bytes.fromhex("55aa00000500000004")
CHANGED = bytes.fromhex("55aa00000600000005")

# Requests the app wrote, keyed by what they did.
REQ_STATUS = bytes.fromhex("55aa00110400000014")
REQ_C1_OFF = bytes.fromhex("55aa001e050000030701002d")
REQ_A_ON = bytes.fromhex("55aa00420500000319010164")


def test_build_frame_matches_the_app():
    assert proto.build_frame(0x11, proto.CMD_STATUS) == REQ_STATUS
    assert proto.build_frame(0x1E, proto.CMD_SET, proto.set_payload(0x07, 0)) == REQ_C1_OFF
    assert proto.build_frame(0x42, proto.CMD_SET, proto.set_payload(0x19, 1)) == REQ_A_ON


@pytest.mark.parametrize("raw", [DEVICE_INFO, FULL_STATUS, C1_DELTA, A_DELTA, SET_ACK, CHANGED])
def test_captured_frames_parse(raw):
    frame = proto.parse_frame(raw)
    assert proto.build_frame(frame.seq, frame.cmd, frame.payload) == raw


def test_bad_checksum_is_rejected():
    with pytest.raises(proto.FrameError):
        proto.parse_frame(C1_DELTA[:-1] + bytes([C1_DELTA[-1] ^ 1]))


@pytest.mark.parametrize("raw", [b"", b"\x01\x02", bytes.fromhex("55aa0000040000ff00")])
def test_garbage_is_rejected(raw):
    with pytest.raises(proto.FrameError):
        proto.parse_frame(raw)


def test_device_info():
    info = proto.decode_device_info(proto.parse_frame(DEVICE_INFO).payload)
    assert info == {
        "vendor": "INJOINIC",
        "model": "AOC-C025",
        "version": "0.1.2",
        "serial": "C70933732292",
        "mac": "C7:09:33:73:22:92",
    }


def test_full_status_then_deltas_merge():
    status = proto.decode_status(proto.parse_frame(FULL_STATUS).payload)
    assert status[proto.TAG_MODE] == 2
    assert status[proto.TAG_TEMPERATURE] == 25
    # C1 was switched off when this was captured; the app turned it on next.
    assert proto.port_values(status, "C1") == {
        "voltage": 0.0, "current": 0.0, "power": 0.0, "on": False,
    }
    assert proto.total_power(status) == 0

    status.update(proto.decode_status(proto.parse_frame(C1_DELTA).payload))
    status.update(proto.decode_status(proto.parse_frame(A_DELTA).payload))
    assert proto.port_values(status, "C1") == {
        "voltage": 19.984, "current": 0.02, "power": 0.3, "on": True,
    }
    assert proto.port_values(status, "A") == {
        "voltage": 12.132, "current": 2.118, "power": 25.6, "on": True,
    }
    assert proto.total_power(status) == pytest.approx(25.9)


def test_missing_values_read_as_none():
    assert proto.port_values({}, "C2") == {
        "voltage": None, "current": None, "power": None, "on": None,
    }
    assert proto.total_power({}) is None
