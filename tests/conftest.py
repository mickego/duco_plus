"""Fixtures: a fake Duco box + a loaded Duco Plus config entry."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestServer
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

sys.path.insert(0, str(Path(__file__).parent))

# pytest-homeassistant-custom-component ships its own `custom_components`
# package; make ours part of it so `custom_components.duco_plus` resolves.
import custom_components  # noqa: E402

_ours = str(Path(__file__).resolve().parents[1] / "custom_components")
if _ours not in custom_components.__path__:
    custom_components.__path__.append(_ours)
from fake_duco import FakeDuco  # noqa: E402

DOMAIN = "duco_plus"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def silent_box() -> FakeDuco:
    return FakeDuco(silent=True)


@pytest.fixture(autouse=True)
def _allow_loopback(socket_enabled):
    """The fake Duco box listens on 127.0.0.1."""
    import pytest_socket

    pytest_socket.socket_allow_hosts(["127.0.0.1", "localhost"], allow_unix_socket=True)
    yield


@pytest.fixture
async def server(silent_box):
    srv = TestServer(silent_box.app)
    await srv.start_server()
    yield srv
    await srv.close()


@pytest.fixture(autouse=True)
def no_frontend():
    """The panel / JS registration needs a running http server; not under test here."""
    with (
        patch("custom_components.duco_plus._async_register_frontend"),
        patch("custom_components.duco_plus._async_register_panel"),
        patch("homeassistant.components.frontend.async_remove_panel"),
    ):
        yield


@pytest.fixture
def entry(server) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Duco Silent",
        unique_id="SN-TEST-1",
        data={"host": f"127.0.0.1:{server.port}"},
    )
