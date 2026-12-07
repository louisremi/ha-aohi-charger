"""Constants for the AOHI Smart Charger integration."""

DOMAIN = "aohi_charger"

CONF_COUNTRY = "country"

# A config entry is either a cloud account or a local server; the two are
# separate entries so one charger can stay on the cloud while another runs
# locally.
CONF_MODE = "mode"
MODE_CLOUD = "cloud"
MODE_LOCAL = "local"
# Bluetooth-only chargers (AOC-C025) have no WiFi, so neither the cloud nor the
# local server can reach them; each is its own entry, keyed on its address.
MODE_BLE = "ble"

CONF_ADDRESS = "address"
CONF_SERIAL = "serial"

# Models the AOHI app registers on the cloud account but drives over Bluetooth
# only. Nothing ever answers for them over MQTT, so the cloud entry skips them.
BLE_ONLY_MODELS = frozenset({"AOC-C025"})

CONF_HOST = "host"
CONF_HTTP_PORT = "http_port"
CONF_MQTT_PORT = "mqtt_port"

DEFAULT_HTTP_PORT = 8099
DEFAULT_MQTT_PORT = 8098

API_BASE_URL = "https://iotservice.iaohi.com"
MQTT_HOST = "iotservice.iaohi.com"
MQTT_WS_PATH = "/ws/iot1/"
MQTT_PORT = 443

UPDATE_INTERVAL_SECONDS = 30
MQTT_REQUEST_TIMEOUT = 10

CPORTS = ("C1", "C2", "C3", "C4")
APORTS = ("A1", "A2")
ALL_PORTS = CPORTS + APORTS

# The two USB-A ports share one power stage: switching either off switches
# both off. They still report power separately. So they get one switch between
# them, and a power sensor each.
APORT_GROUP_KEY = "A"

# Charging mode, as shown in the app's mode picker on the device screen.
# The exact behavioral difference between them isn't documented by AOHI;
# these are just the labels the app itself uses.
MODES = {1: "Turbo", 2: "Smart", 3: "Custom"}

# The AOC-C025's mode numbers, checked against the charger's own screen: each
# value was written and the screen read back.
BLE_MODES = {1: "Turbo", 2: "Smart", 3: "Manual"}


def signal_new_device(entry_id: str) -> str:
    """Dispatcher signal fired when a new device is discovered under this entry."""
    return f"{DOMAIN}_new_device_{entry_id}"
