"""Shared fixtures."""
import pytest


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components/ in every test."""
    yield


@pytest.fixture(autouse=True)
def auto_enable_bluetooth(enable_bluetooth):
    """Mock Home Assistant's Bluetooth stack in every test.

    The integration depends on bluetooth_adapters, so any test that sets up
    an entry also sets up the real bluetooth component. On CI runners that
    opens a BlueZ management socket, which pytest-socket blocks. Doing it
    here instead of per test means a new test file cannot forget it.
    """
    yield
