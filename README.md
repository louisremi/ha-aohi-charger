# AOHI Smart Charger for Home Assistant

A custom [Home Assistant](https://www.home-assistant.io/) integration for AOHI's WiFi-connected
smart USB chargers (confirmed working with the **AOHI Future AI 280W Smart Desktop Charger**,
model `AOC-C022`).

> **Unofficial project.** This integration was built by reverse-engineering the traffic of the
> official AOHI Android app. It is not affiliated with, endorsed by, or supported by AOHI or
> I4SEASON (the underlying IoT platform vendor). Use at your own risk.

## Features

- Config flow setup (email / password / country — the same credentials as the AOHI app)
- One master **Power** switch per charger
- One switch per USB-C port (`C1`-`C4`), and one **USB-A Ports** switch for both USB-A ports:
  the charger can only switch `A1` and `A2` together
- A **Charging Mode** selector (Turbo / Smart / Custom)
- Sensors:
  - power (W) per USB port, including `A1` and `A2` separately
  - total output power (W)
  - device temperature (°C)
  - WiFi signal strength (dBm, diagnostic)
- Serial number and MAC address shown on the device info page
- Automatically picks up additional chargers added to your AOHI account later — no restart
  needed, just pair the new device in the AOHI app and it shows up as a new device in
  Home Assistant within about 30 seconds

### Upgrading from 1.0.8 or earlier: USB-A switches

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

Confirmed on the AOHI Future AI 280W Smart Desktop Charger (`AOC-C022`). Other AOHI/I4SEASON
WiFi devices that share the same app and cloud API may work too, since the port layout is read
dynamically from the device's own status payload — but only 6-port (`C1-C4` + `A1-A2`) desktop
chargers have actually been tested. Please open an issue (ideally with a packet capture) if you
try it on something else.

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
