# Device-side protocol notes

What the **charger itself** says to the cloud, captured by pointing a real AOC-C022 at the
[capture server](capture-server/) on a LAN address. This is distinct from the *app*-side protocol
the integration speaks, which is documented in the top-level [README](../README.md).

Everything here was observed on real hardware (firmware `1.0.16`, MCU `1.2.0`) unless marked
otherwise.

## BLE provisioning

Corrections to the assumptions the tooling was originally built on:

| | Assumed | Actually observed |
|---|---|---|
| Advertised name | prefix `7231N` | **`AOC-C022-9a`** — model plus the last byte of the WiFi MAC |
| BLE address | — | WiFi MAC **+1** (WiFi `…:71:9a` → BLE `…:71:9B`) |
| ATT MTU | possibly as low as 23, fragmentation feared | **517** negotiated; the 126-byte SetCloudHost frame fits in one write with room to spare |
| Write characteristic | `07af27a5-…` write-without-response | `07af27a5-…` is **write-with-response only**; writing as write-without-response is silently dropped |

Confirmed as documented by [atc1441](https://github.com/atc1441/AOHi_280W_Charger_Hacking): the
`0x55AA` framing, running-sum checksum, big-endian TX / little-endian RX lengths, the GATT UUIDs,
and the `cmd 0x01` / `0x09` payload field offsets.

**`SetCloudHost` on its own does nothing.** It is acknowledged and then discarded. The charger
commits new endpoints only as part of completing its WiFi setup, so `SetCloudHost` (`0x10`) must be
followed by `ConnectWiFi` (`0x05`) in the same session:

```
0x10  SetCloudHost   host1[39] + host2[39] + host3[39]   (117 bytes)
0x05  ConnectWiFi    ssid[33]  + password[33]            (66 bytes)
```

`ConnectWiFi` uses the same field layout as the first 66 bytes of the `0x09` reply, so an
already-provisioned charger can be re-pointed by reading its credentials back and sending them
straight in — no factory reset, and no need to know the WiFi password.

This was established the expensive way. Two `SetCloudHost` writes were made without a following
`ConnectWiFi`, both acknowledged, the second with known-good values, with a power-cycle in between.
The charger returned to its previous server every time, and the newly written host1 — plain HTTP,
so no transport subtleties apply — was never contacted at all.

> Two earlier readings of this were wrong and are worth recording. First, that a short press
> preserves the configuration and lets endpoints simply be rewritten. Then, that a factory reset is
> what makes a write stick. Both were inferred from the charger staying on its old server, which is
> equally consistent with the write being ignored — which is what was actually happening. The
> acknowledgement in between made the write look successful and misled both readings.

**`SetCloudHost` (`0x10`) is acknowledged regardless of whether it is honoured**, with an empty
reply frame:

```
TX  55 AA 01 07 10 00 00 75 <117-byte payload> FF
RX  55 AA 00 00 10 00 00 00 0F                      cmd=0x10 len=0
```

Worth waiting for, but **the acknowledgement does not mean the value was stored** — it is returned
just the same when the write is subsequently discarded. It only proves the frame was well formed
and reached the device.

**New endpoints take effect only once the charger reconnects**, so one that has not completed WiFi
setup or been power-cycled will still be talking to its old server. Combined with the above,
"nothing arrived at the new server" has three distinct causes worth separating: the write was
discarded because no `ConnectWiFi` followed it; it was stored but the charger has not reconnected
yet; or it was stored correctly but host2 was not `wss://`. Only the third leaves any trace at the
new server, and only on the MQTT leg — which is why host1 is the useful thing to watch.

**No command reads the current cloud host back.** `0x02, 0x06, 0x07, 0x08, 0x0A, 0x0B, 0x0D, 0x0E,
0x0F, 0x11` were all probed with an empty payload and none replied. This was re-tested on firmware
1.0.16 with `0x02, 0x06, 0x0E, 0x0F, 0x11` and again produced no reply of any kind, so the question
is settled: restoring the factory endpoints is done by factory reset and re-adding in the app,
which rewrites them.

## USB-A ports

`A1` and `A2` share one power stage. Measured on an `AOC-C022` through the local server:

- **Switching:** a `cmd:6` that turns either port off turns both off. One request can carry both:
  `{"state":{"aPorts":[{"name":"A1",…,"poweron":false},{"name":"A2",…,"poweron":false}]}}` is
  acknowledged with both ports in the reply, and neither `cPorts` entry changes.
- **Power:** reported per port. A device moved from `A2` to `A1` moved its reading with it, and
  two devices read different values on each port.
- **Supply:** both ports drop to 0 V together for a moment when a device is plugged in or
  removed, consistent with one shared output renegotiating.
- **Units:** `aPorts` report `voltage` as `500` and `current` as `50` for 5 V and 0.5 A,
  i.e. 10 mV and 10 mA steps (500 × 50 = 2.5 W matches the reported `power` of `250`).

## Cloud bootstrap sequence

On boot the charger works through this chain before it will do anything else. Each response shape
below was confirmed by replaying the charger's own captured credentials against AOHI's real cloud —
guessing at the shapes did not work, and a response padded with extra plausible fields was rejected
outright.

### 1. `POST <host1>/iot1/device/login`

```json
{"clientId":"<32 hex>","clientSecret":"<32 hex>",
 "deviceSn":"<32 char serial>","bizuserId":"<digits>"}
```

The charger carries its own baked-in credentials, unrelated to the account login the app uses.

```json
{"code":0,"msg":"ok","data":{"access_token":"<40 hex>","expires_in":604800,
                             "scope":"all","token_type":"Bearer"}}
```

### 2. `GET <host1>/iot1/device/mqtt/info`

Sent with `Authorization: Bearer <access_token>`.

```json
{"code":0,"msg":"ok","data":{"clientId":"dev_<serial>",
                             "username":"<40 hex>","password":"<40 hex>"}}
```

Note the `dev_<serial>` convention: the charger and the app occupy **different** client-id
namespaces (`dev_…` vs `app_<user_id>`), which is why they never evict each other upstream.

Once satisfied, this is requested once and the result is persisted in flash — it is not re-fetched
on subsequent boots.

### 3. `GET <host1>/iot1/time/second`

```json
{"code":0,"msg":"ok","data":1786808622}
```

A bare Unix timestamp, not an object.

### 4. `POST <host1>/iot1/weather/current`

Same body as `device/login`. This is what populates the `city` and `cityTemp` fields that appear in
the app-side `cmd:3` status payload, and what the charger shows on its screen.

```json
{"code":0,"msg":"ok","data":{"city":"France_Lyon",
  "condition":{"text":"Sunny","icon":"//cdn.weatherapi.com/weather/64x64/day/113.png","code":1000},
  "temp_c":37.5,"temp_f":99.5,"time_zone":"Europe/Paris","zone_offset":7200}}
```

Steps 3 and 4 continue on a loop for as long as the charger is running.

## Transport

The two legs have **different** transport requirements, which cost some confusion to establish:

| Leg | Requirement |
|---|---|
| host1 (REST) | plain `http://` is fine — no TLS, no certificate |
| host2 (MQTT) | **`wss://` is mandatory.** Given `ws://` the charger opens no socket at all — silently, with no connection attempt, which is easily mistaken for "the URL was never stored" |

**A self-signed certificate is accepted.** This contradicts atc1441's note that self-signed certs
are rejected; on firmware 1.0.16 the charger completed a TLS 1.2 handshake (`AES256-SHA256`)
against a self-signed cert carrying an IP SAN, and went straight on to MQTT. **No domain and no
certificate authority are needed** — `openssl req -x509` against your LAN IP is enough.

The `ClientHello` offers only legacy RSA suites and sends **no SNI** (expected for an IP literal),
so the certificate's IP SAN is what matters, not its CN.

## Local control: working

> Implemented as the [AOHI Local Server add-on](https://github.com/louisremi/ha-aohi-local-server).
> What follows is what that add-on has to do, and why.

With host1 on plain HTTP and host2 on TLS, the charger completes the whole chain and connects:

```
TLS handshake OK from 192.168.1.35 (TLSv1.2, AES256-SHA256)
WEBSOCKET OPEN /ws/iot1/
MQTT CONNECT protocol=MQIsdp level=3 keepalive=30s
             clientId="dev_<serial>"
             willTopic="lwt/I4SEASON/<serial>"
```

Note it speaks **MQTT 3.1 (`MQIsdp`, protocol level 3)**, not the 3.1.1 the app uses.

It then subscribes to:

- `dev/I4SEASON/<serial>/command/request` (qos 1) — where commands are sent, as with the cloud
- `dev/I4SEASON/<serial>/weather/reply` (qos 0) — not seen from the app side
- `dev/time/sync` (qos 0) — not seen from the app side

and publishes its LWT plus a continuous stream on `dev/I4SEASON/<serial>/command/reply`, in exactly
the payload format the integration already parses — `cmd:1` presence, `cmd:5` device info, and the
partial `cmd:4` telemetry frames.

## Historical note: why this looked impossible for a while

With host1 set to `http://<lan-ip>:8099` and host2 to `ws://<lan-ip>:8099/ws/`, the charger:

- completed every HTTP step above, repeatedly and happily;
- **never opened a WebSocket, and never made any non-HTTP connection at all** — no TLS
  `ClientHello`, nothing. Verified with a `clientError` handler that logs anything arriving on the
  port that isn't well-formed HTTP: 309 HTTP requests, zero others.

Both conclusions drawn from that at the time turned out to be **wrong**, and are recorded here as a
warning:

- *"Since it is not attempting the connection, this is not a TLS-rejection problem."* — false. It
  was precisely a transport problem: the firmware discards a `ws://` URL without ever opening a
  socket, so "refuses to use it" and "never stored it" produce identical evidence.
- *"host2 was probably never stored, so the 3 × 39-byte offsets must be wrong."* — false. The
  offsets are exactly as documented; host2 was stored correctly the whole time.

This was resolved by provisioning host1, host2 and host3 to **three different ports** in one
reprovision, with raw TCP listeners on the latter two. host2's port immediately received a TLS
`ClientHello`; host3's received nothing. That established in a single reset that host2 is stored
exactly where assumed, that `wss://` is required, and that host3 is unused.

The lesson worth keeping: a silent absence of connections is ambiguous evidence. Distinguishing
"never stored" from "stored but unusable" needed an experiment where the two predict *different*
observations, not more staring at the same log.

## Restoring a charger

Factory reset, then re-add in the AOHI app. The app rewrites the cloud hosts as part of normal
provisioning, so the original URLs never need to be known. Home Assistant entities are keyed on the
serial number and come back by themselves.

## AOC-C025 (240W Smart Charger): Bluetooth only

The `AOC-C025` has **no WiFi**. The AOHI app registers it on the account, so it appears in
`/iot1/device/list`, but drives it over BLE alone; nothing ever answers for it on MQTT. This was
worked out from an Android HCI snoop log of the app (firmware `0.1.2`), then confirmed against
the charger from a laptop. It is implemented in
[`ble_protocol.py`](../custom_components/aohi_charger/ble_protocol.py).

### Advertising and GATT

- Name: **`AOC-C025_<serial>`**, where the serial is the public BLE MAC without separators
  (`C7:09:33:73:22:92` → `AOC-C025_C70933732292`).
- Advertised services: `0xFFFF` and `0xFAF0`. No pairing or bonding is needed.
- Service `0xFFFF` carries the app protocol:
  - write `07af27a5-9c22-11ea-9afe-02fcdc4e7412` (write without response): requests;
  - notify `00001234-0000-1000-8000-00805f9b34fb`: replies and events.
- Service `0xFAF0` (`faf1` read, `faf2` write-without-response, `faf3` notify, `faf4`
  read/write/notify) is never touched by the app.

The write characteristic is the one the `AOC-C022` uses for WiFi provisioning, but the framing
differs.

### Framing

```
55 AA | 00 | seq | cmd | len (3 bytes, big-endian) | payload | checksum
checksum = (sum of every byte from the 00 up to the end of the payload) - 1, & 0xFF
```

Requests carry an incrementing `seq`; replies always carry `seq` 0, so they are matched on
`cmd`. Payloads are TLV: `tag (1) | length (1) | value`, numbers big-endian.

### Commands

| cmd | Request | Reply |
|---|---|---|
| `1` | empty | Device info: `01` vendor (`INJOINIC`), `02` model, `03` firmware, `04` serial, `05` MAC (6 bytes) |
| `2` | empty | `01` `MISSION`, `02` `00`, `03` a version: an internal component |
| `3` | empty | Four more firmware versions (`0.4.0`, `0.2.7`, `0.1.3`, `0.2.2`) |
| `4` | empty | **Status.** All fields on the first request after connecting; afterwards **only what changed** since the last reply |
| `5` | TLV entries to set (the app sends one, 1-byte value) | Empty acknowledgement |
| `6` | — | Sent **by the charger**, unprompted, whenever something changed (several times a second while a device negotiates). The app answers each with a `cmd 4` |

### Status and settings tags

| Tag | Meaning | Unit |
|---|---|---|
| `01` | Charging mode (writable): `1` Turbo, `2` Smart, `3` Manual (checked on the charger's screen) | — |
| `02` | Internal temperature | °C |
| `03` / `08` / `0D` / `15` | Voltage of C1 / C2 / C3 / A | mV |
| `04` / `09` / `0E` / `16` | Current of C1 / C2 / C3 / A | mA |
| `05` / `0A` / `0F` / `17` | Power of C1 / C2 / C3 / A | 0.1 W |
| `07` / `0C` / `11` / `19` | Port on/off, writable (`1` / `0`). **Reads `1` only while the port is supplying a device**: an empty port reads `0` either way | — |
| `1A` | Written by the app (`1` then `0`), never reported in status. Writing either value is acknowledged with no visible effect; not identified | — |

Switching the screen off and on with the charger's touch button sends nothing on either service,
and no status tag changes, so the screen is not visible over BLE.

Switching a port off holds: a device unplugged and plugged back into a port that is off does
not charge. The units were checked against each other: C1 reported 19968 mV × 3602 mA next to a power
of 719, i.e. 71.9 W.

### Example

Turn C1 off, then read what changed:

```
→ 55 AA 00 1E 05 00 00 03 07 01 00 2D          cmd 5, set 07 = 0
← 55 AA 00 00 05 00 00 00 04                   ack
← 55 AA 00 00 06 00 00 00 05                   something changed
→ 55 AA 00 1F 04 00 00 00 22                   cmd 4
← 55 AA 00 00 04 00 00 15 03 04 00 00 00 00 04 04 00 00 00 00
        05 04 00 00 00 00 07 01 00 38          C1: 0 mV, 0 mA, 0 W, off
```
