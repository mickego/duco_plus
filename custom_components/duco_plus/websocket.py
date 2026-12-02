"""Websocket API used by the dashboard cards."""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
import voluptuous as vol

from .coordinator import build_snapshot
from .services import get_coordinator


def _snapshots(hass: HomeAssistant, entry_id: str | None) -> list[dict[str, Any]]:
    from .const import DOMAIN

    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if entry_id:
        entries = [e for e in entries if e.entry_id == entry_id]
    return [build_snapshot(e.runtime_data) for e in entries]


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_snapshot)
    websocket_api.async_register_command(hass, ws_subscribe)


@websocket_api.websocket_command(
    {vol.Required("type"): "duco_plus/snapshot", vol.Optional("entry_id"): str}
)
@callback
def ws_snapshot(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Return the current state of one or all boxes."""
    connection.send_result(msg["id"], {"boxes": _snapshots(hass, msg.get("entry_id"))})


@websocket_api.websocket_command(
    {vol.Required("type"): "duco_plus/subscribe", vol.Optional("entry_id"): str}
)
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Push a snapshot immediately and after every update."""
    entry_id = msg.get("entry_id")
    msg_id = msg["id"]

    entries = [
        e
        for e in hass.config_entries.async_loaded_entries("duco_plus")
        if not entry_id or e.entry_id == entry_id
    ]
    coordinators = [e.runtime_data for e in entries]

    @callback
    def _push() -> None:
        connection.send_message(
            websocket_api.event_message(msg_id, {"boxes": _snapshots(hass, entry_id)})
        )

    for coordinator in coordinators:
        coordinator.push_listeners.append(_push)

    @callback
    def _unsub() -> None:
        for coordinator in coordinators:
            if _push in coordinator.push_listeners:
                coordinator.push_listeners.remove(_push)

    connection.subscriptions[msg_id] = _unsub
    connection.send_result(msg_id)
    _push()


__all__ = ["async_register_websocket", "get_coordinator"]
