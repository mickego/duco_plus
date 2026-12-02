"""Duco Plus – Home Assistant integration for Duco ventilation boxes."""

from __future__ import annotations

import logging
from pathlib import Path

from duco_connectivity import DucoClient

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, PANEL_ELEMENT, PANEL_URL_PATH, URL_BASE
from .coordinator import DucoPlusConfigEntry, DucoPlusCoordinator
from .services import async_register_services
from .websocket import async_register_websocket

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.FAN,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]

FRONTEND_DIR = Path(__file__).parent / "frontend"
JS_FILE = "duco-plus.js"
_FRONTEND_KEY = f"{DOMAIN}_frontend_ready"


def _module_url(hass: HomeAssistant) -> str:
    return f"{URL_BASE}/{JS_FILE}?v={_integration_version()}"


def _integration_version() -> str:
    import json

    try:
        return json.loads((Path(__file__).parent / "manifest.json").read_text())["version"]
    except (OSError, KeyError, ValueError):
        return "0"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services, websocket commands and the card bundle once."""
    async_register_services(hass)
    async_register_websocket(hass)

    await _async_register_frontend(hass)
    return True


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Serve the card bundle and load it on every dashboard."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(URL_BASE, str(FRONTEND_DIR), cache_headers=False)]
    )
    # Makes <duco-plus-*-card> available on every dashboard without
    # having to add a Lovelace resource by hand.
    frontend.add_extra_js_url(hass, _module_url(hass))


async def _async_register_panel(hass: HomeAssistant) -> None:
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name=PANEL_ELEMENT,
        frontend_url_path=PANEL_URL_PATH,
        module_url=_module_url(hass),
        sidebar_title="Ventilation",
        sidebar_icon="mdi:hvac",
        require_admin=False,
        config={},
    )


async def async_setup_entry(hass: HomeAssistant, entry: DucoPlusConfigEntry) -> bool:
    """Set up a Duco box."""
    client = DucoClient(async_get_clientsession(hass), entry.data[CONF_HOST])
    coordinator = DucoPlusCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    entry.async_on_unload(coordinator.async_shutdown_boosts)

    if not hass.data.get(_FRONTEND_KEY):
        await _async_register_panel(hass)
        hass.data[_FRONTEND_KEY] = True
    return True


async def _async_options_updated(hass: HomeAssistant, entry: DucoPlusConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: DucoPlusConfigEntry) -> bool:
    """Unload a Duco box."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        others = [
            e
            for e in hass.config_entries.async_loaded_entries(DOMAIN)
            if e.entry_id != entry.entry_id
        ]
        if not others and hass.data.pop(_FRONTEND_KEY, None):
            frontend.async_remove_panel(hass, PANEL_URL_PATH)
    return unloaded
