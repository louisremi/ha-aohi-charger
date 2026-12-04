# AOHI Smart Charger for Home Assistant

A custom [Home Assistant](https://www.home-assistant.io/) integration for AOHI's smart USB
chargers: the WiFi **AOHI Future AI 280W Smart Desktop Charger** (`AOC-C022`) and the
Bluetooth-only **AOHI 240W Smart Charger** (`AOC-C025`).

> **Unofficial project.** This integration was built by reverse-engineering the traffic of the
> official AOHI Android app. It is not affiliated with, endorsed by, or supported by AOHI or
> I4SEASON (the underlying IoT platform vendor). Use at your own risk.

## Features

- Config flow setup (email / password / country — the same credentials as the AOHI app), or
  Bluetooth discovery for the `AOC-C025`
- One master **Power** switch per charger
- One switch per USB-C port, and on the `AOC-C022` one **USB-A Ports** switch for both USB-A
  ports: that charger can only switch `A1` and `A2` together
- A **Charging Mode** selector (Turbo / Smart / Custom; Turbo / Smart / Manual on the `AOC-C025`)
- Sensors:
  - power (W) per USB port, including `A1` and `A2` separately
  - total output power (W)
  - device temperature (°C)
  - WiFi signal strength (dBm, diagnostic)
- Serial number and MAC address shown on the device info page
- Automatically picks up additional chargers added to your AOHI account later — no restart
  needed, just pair the new device in the AOHI app and it shows up as a new device in
  Home Assistant within about 30 seconds

### Upgrading from 1.1.0 or earlier: USB-A switches

Earlier versions had a switch per USB-A port (`switch.<charger>_port_a1` and `_port_a2`), but
switching either one off switched both ports off. They are replaced by a single
`switch.<charger>_usb_a_ports`, and the old two are removed on update. **Automations, scripts and
dashboards that use them need pointing at the new switch.** The per-port power sensors are
unchanged.

## How it works

The AOHI app talks to a cloud backend at `iotservice.iaohi.com`:

1. `POST /iot1/user/login` — plain email/password login, returns a bearer token
2. `GET /iot1/device/list` — lists the chargers on your account
3. `GET /iot1/mqtt/userinfo` — returns credentials for the realtime channel
4. `wss://iotservice.iaohi.com/ws/iot1/` — an **MQTT-over-WebSocket** connection (subprotocol
   `mqtt`) used for both status updates and control, under topics named
   `dev/I4SEASON/<device-serial>/...`

This integration re-implements that same flow using [paho-mqtt](https://pypi.org/project/paho-mqtt/)
for the realtime channel, wired into Home Assistant's `DataUpdateCoordinator` for polling.

## Installation

### HACS (recommended)

[![Open this repository inside your Home Assistant instance's Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=louisremi&repository=ha-aohi-charger&category=integration)

The button opens this repository in HACS on your own Home Assistant. Install **AOHI Smart
Charger**, then restart Home Assistant.

If the button does nothing — it relies on
[My Home Assistant](https://my.home-assistant.io/), which has to be enabled on your instance —
add it by hand instead:

1. In HACS, open the three-dot menu → **Custom repositories**
2. Add `https://github.com/louisremi/ha-aohi-charger` with category **Integration**
3. Install "AOHI Smart Charger"
4. Restart Home Assistant

### Manual

1. Copy `custom_components/aohi_charger` into your Home Assistant `config/custom_components/`
   directory
2. Restart Home Assistant

## Configuration

[![Add the integration to your Home Assistant instance.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=aohi_charger)

Or by hand: **Settings → Devices & Services → Add Integration →** search for "AOHI Smart Charger".

You will be asked to choose between two modes:

- **Cloud** — enter the same email, password and country you use in the AOHI mobile app.
- **Local server** — for chargers pointed at the
  [AOHI Local Server add-on](https://github.com/louisremi/ha-aohi-local-server) instead of AOHI's
  cloud. The address is prefilled with the machine Home Assistant runs on.

## Supported devices

| Model | Name | Connection | Entities |
|---|---|---|---|
| `AOC-C022` | Future AI 280W Smart Desktop Charger | WiFi: AOHI cloud, or the [local server](https://github.com/louisremi/ha-aohi-local-server) | Power switch, one switch and power sensor per port (`C1`-`C4`, `A1`-`A2`), charging mode, temperature, total power, signal strength |
| `AOC-C025` | 240W Smart Charger | Bluetooth only | One switch and power sensor per port (`C1`-`C3`, `A`), voltage and current per port (disabled by default), charging mode, temperature, total power. No power switch: the charger has no power button. |

Other AOHI/I4SEASON devices that share the same app may work too, but have not been tested.
Please open an issue (ideally with a packet capture) if you try one.

### Bluetooth chargers (`AOC-C025`)

The `AOC-C025` has no WiFi: the AOHI app drives it over Bluetooth only. It still shows up on
your AOHI account, but the cloud entry skips it, because nothing would ever answer for it there.

- Home Assistant needs a Bluetooth adapter or an
  [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) **with active
  connections** within range of the charger.
- It is discovered automatically. You can also add it by hand: **Add Integration → AOHI Smart
  Charger → Bluetooth charger**.
- **Home Assistant keeps a Bluetooth connection open to the charger, and the charger accepts only
  one at a time, so the AOHI phone app cannot connect while the entry is enabled.** Disable the
  entry to use the app, then re-enable it.
- The charger reports a port as on only while it is powering something, so an empty port that
  is switched on shows as on because Home Assistant remembers asking for it, not because the
  charger confirmed it. A port switched off stays off even if a device is plugged in.

If the charger was already on your AOHI account, its old cloud device (with the `AOC-C022`'s
entities, all unavailable) is removed automatically once you update.

## Experimental: local control research

The integration above needs AOHI's cloud. [`tools/`](tools/) holds early, **entirely optional**
research towards running without it, based on [atc1441's finding][atc] that the charger can be
told over BLE to talk to a different server:

- a Web Bluetooth tool to repoint the charger (and put it back), and
- a capture server that logs what the charger says, so the protocol can be worked out.

Neither has been tested against real hardware yet, and there's an unresolved question about
whether the firmware will accept an unencrypted local endpoint at all. **Nothing here is required
for normal use** — read [`tools/README.md`](tools/README.md) before touching it.

[atc]: https://github.com/atc1441/AOHi_280W_Charger_Hacking

## Contributing

Issues and pull requests are welcome. If you're reverse-engineering a related AOHI/I4SEASON
device, a WebSocket/MQTT capture of the AOHI app talking to it is the most useful thing you can
attach to an issue.

## License

[MIT](LICENSE)
