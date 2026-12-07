"""Pruning devices the AOHI account no longer lists."""
from types import SimpleNamespace

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aohi_charger import _async_prune_stale_devices, _owned_only_by
from custom_components.aohi_charger.const import DOMAIN


def test_owner_from_config_entry_id():
    """Home Assistant 2027.1+: one config entry per device, as config_entry_id."""

    class Device:
        config_entry_id = "a"

        @property
        def config_entries(self):
            raise AssertionError("deprecated config_entries must not be read")

    assert _owned_only_by(Device(), "a")
    assert not _owned_only_by(Device(), "b")


def test_owner_from_config_entries():
    """Before 2027.1: config_entries only, possibly shared."""
    assert _owned_only_by(SimpleNamespace(config_entries={"a"}), "a")
    assert not _owned_only_by(SimpleNamespace(config_entries={"a", "b"}), "a")


async def test_unlisted_device_is_removed_listed_one_kept(hass: HomeAssistant):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    kept = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "KEPT")}
    )
    gone = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "GONE")}
    )

    _async_prune_stale_devices(hass, entry, {"KEPT"})

    assert registry.async_get(kept.id) is not None
    assert registry.async_get(gone.id) is None


async def test_empty_listing_prunes_nothing(hass: HomeAssistant):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    device = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "X")}
    )
    _async_prune_stale_devices(hass, entry, set())
    assert registry.async_get(device.id) is not None
