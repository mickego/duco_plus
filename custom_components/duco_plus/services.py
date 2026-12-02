"""Domain services (usable from automations and from the dashboard cards)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import homeassistant.helpers.config_validation as cv
import voluptuous as vol

from .const import DOMAIN, LEVEL_NAMES
from .coordinator import DucoPlusCoordinator

ATTR_ENTRY = "config_entry_id"
ATTR_NODE = "node_id"
ATTR_LEVEL = "level"
ATTR_STATE = "state"
ATTR_MINUTES = "minutes"

_BASE = {
    vol.Optional(ATTR_ENTRY): cv.string,
    vol.Optional(ATTR_NODE): vol.Coerce(int),
}

SET_LEVEL_SCHEMA = vol.Schema(
    {
        **_BASE,
        vol.Required(ATTR_LEVEL): vol.All(vol.Lower, vol.In(list(LEVEL_NAMES))),
        vol.Optional(ATTR_MINUTES): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440)),
    }
)
SET_STATE_SCHEMA = vol.Schema({**_BASE, vol.Required(ATTR_STATE): vol.All(cv.string, vol.Upper)})
TARGET_SCHEMA = vol.Schema(_BASE)


def get_coordinator(hass: HomeAssistant, entry_id: str | None) -> DucoPlusCoordinator:
    """Return the coordinator for an entry id, or the only/first loaded one."""
    entries = [e for e in hass.config_entries.async_loaded_entries(DOMAIN)]
    if entry_id:
        for entry in entries:
            if entry.entry_id == entry_id:
                return entry.runtime_data
        raise ServiceValidationError(f"Unknown Duco Plus config entry: {entry_id}")
    if not entries:
        raise ServiceValidationError("No Duco Plus box is set up")
    return entries[0].runtime_data


def _node(coordinator: DucoPlusCoordinator, call: ServiceCall) -> int:
    node_id = call.data.get(ATTR_NODE)
    if node_id is None:
        node_id = coordinator.box_node_id
    if node_id is None:
        raise ServiceValidationError("No ventilation node found")
    return node_id


def async_register_services(hass: HomeAssistant) -> None:
    """Register services once."""

    async def set_level(call: ServiceCall) -> None:
        coordinator = get_coordinator(hass, call.data.get(ATTR_ENTRY))
        await coordinator.async_set_level(
            _node(coordinator, call), call.data[ATTR_LEVEL], call.data.get(ATTR_MINUTES)
        )

    async def set_state(call: ServiceCall) -> None:
        coordinator = get_coordinator(hass, call.data.get(ATTR_ENTRY))
        node_id = _node(coordinator, call)
        state = call.data[ATTR_STATE]
        options = coordinator.options_for(node_id)
        if options and state not in options:
            raise ServiceValidationError(
                f"State {state} is not offered by this node. Available: {', '.join(options)}"
            )
        await coordinator.async_set_state(node_id, state)

    async def cancel_boost(call: ServiceCall) -> None:
        coordinator = get_coordinator(hass, call.data.get(ATTR_ENTRY))
        await coordinator.async_cancel_boost(_node(coordinator, call))

    async def refresh(call: ServiceCall) -> None:
        coordinator = get_coordinator(hass, call.data.get(ATTR_ENTRY))
        await coordinator.async_request_refresh()

    hass.services.async_register(DOMAIN, "set_level", set_level, schema=SET_LEVEL_SCHEMA)
    hass.services.async_register(DOMAIN, "set_state", set_state, schema=SET_STATE_SCHEMA)
    hass.services.async_register(DOMAIN, "cancel_boost", cancel_boost, schema=TARGET_SCHEMA)
    hass.services.async_register(DOMAIN, "refresh", refresh, schema=TARGET_SCHEMA)


__all__ = ["async_register_services", "get_coordinator", "HomeAssistantError"]
